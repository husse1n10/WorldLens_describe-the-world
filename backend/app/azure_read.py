"""Opt-in OCR for one protected frame using Azure Document Intelligence Read."""
import asyncio
import re
from contextlib import suppress
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from .cloud_budget import Throttled, read_budget, retry_seconds
import sqlite3

API_VERSION = "2024-11-30"
AZURE_READ_CONSENT_VERSION = "2026-11-azure-read-v1"
AZURE_SIGN_CONSENT_VERSION = "2026-11-azure-sign-v1"
AZURE_QUESTION_CONSENT_VERSION = "2026-11-azure-question-v1"
MODEL_PATH = "/documentintelligence/documentModels/prebuilt-read"
RESULT_PATH = f"{MODEL_PATH}/analyzeResults/"
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MIN_WORD_CONFIDENCE = 0.80
ENDPOINT = re.compile(r"https://[a-z0-9][a-z0-9-]{0,62}\.cognitiveservices\.azure\.com/?", re.IGNORECASE)


class AzureReadError(Exception):
    """Azure returned no usable response."""


def result_url(endpoint: str, location: str) -> str:
    parsed = urlsplit(location)
    if (
        parsed.scheme != "https"
        or parsed.netloc.casefold() != urlsplit(endpoint).netloc.casefold()
        or not parsed.path.startswith(RESULT_PATH)
    ):
        raise AzureReadError("Azure returned an invalid operation location.")
    try:
        result_id = UUID(parsed.path.removeprefix(RESULT_PATH))
    except ValueError as exc:
        raise AzureReadError("Azure returned an invalid operation ID.") from exc
    return f"{endpoint}{RESULT_PATH}{result_id}"


def _spans(items):
    for item in items:
        offset, length = item.get("offset"), item.get("length")
        if type(offset) is int and type(length) is int and offset >= 0 and length > 0:
            yield offset, offset + length


def confident_lines(result: dict) -> list[str]:
    lines = []
    for page in result.get("pages", []):
        words = []
        for word in page.get("words", []):
            score = word.get("confidence")
            reliable = type(score) in (int, float) and MIN_WORD_CONFIDENCE <= score <= 1
            words.extend((start, end, reliable) for start, end in _spans([word.get("span", {})]))
        for line in page.get("lines", []):
            text = " ".join(line.get("content", "").split())
            spans = list(_spans(line.get("spans", [])))
            matches = [reliable for start, end, reliable in words
                       if any(start < b and a < end for a, b in spans)]
            if 0 < len(text) <= 500 and matches and all(matches):
                lines.append(text)
                if len(lines) == 15:
                    return lines
    return lines


def _poll_delay(response: httpx.Response) -> float:
    return retry_seconds(response.headers.get("retry-after", "1"))


async def read_frame(endpoint: str, key: str, image: bytes, *, transport=None) -> list[str]:
    if not 0 < len(image) <= MAX_IMAGE_BYTES:
        raise AzureReadError("The snapshot is outside the Azure Read size limit.")
    endpoint = endpoint.rstrip("/")
    if not ENDPOINT.fullmatch(endpoint):
        raise AzureReadError("The Azure Read endpoint is invalid.")
    params = {"api-version": API_VERSION}
    headers = {"Ocp-Apim-Subscription-Key": key}
    operation = None
    async with httpx.AsyncClient(
        timeout=5, follow_redirects=False, trust_env=False, headers=headers, transport=transport,
    ) as client:
        try:
            async with asyncio.timeout(15):
                response = await client.post(
                    f"{endpoint}{MODEL_PATH}:analyze",
                    params=params,
                    headers={"Content-Type": "application/octet-stream"},
                    content=image,
                )
                if response.status_code == 429:
                    raise Throttled(response)
                if response.status_code != 202:
                    raise AzureReadError("Azure did not accept the snapshot.")
                operation = result_url(endpoint, response.headers.get("operation-location", ""))
                while True:
                    await asyncio.sleep(_poll_delay(response))
                    budget = read_budget.get()
                    if budget:
                        with suppress(sqlite3.Error):
                            await asyncio.to_thread(budget.count_poll)
                    response = await client.get(operation, params=params)
                    if response.status_code == 429:
                        if budget:
                            with suppress(sqlite3.Error):
                                await asyncio.to_thread(budget.pause, "read", _poll_delay(response))
                        continue
                    response.raise_for_status()
                    payload = response.json()
                    status = payload.get("status")
                    if status == "succeeded":
                        return confident_lines(payload["analyzeResult"])
                    if status not in ("notStarted", "running"):
                        raise AzureReadError("Azure could not read the snapshot.")
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise AzureReadError("Azure Read was unavailable or returned an invalid result.") from exc
        finally:
            if operation:
                with suppress(httpx.HTTPError, TimeoutError):
                    async with asyncio.timeout(2):
                        await client.delete(operation, params=params)
