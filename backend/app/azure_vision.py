"""Describe one protected image with Azure Vision Image Analysis."""

import httpx

from .cloud_budget import Throttled
from .azure_read import ENDPOINT, MAX_IMAGE_BYTES

AZURE_VISION_CONSENT_VERSION = "2026-11-azure-vision-v1"
MIN_CONFIDENCE = 0.60


class AzureVisionError(Exception):
    """Azure Vision did not return a usable caption."""


def _label(item, field, limit):
    score = item.get("confidence")
    value = item.get(field)
    if (
        type(score) in (int, float) and MIN_CONFIDENCE <= score <= 1
        and isinstance(value, str)
    ):
        return " ".join(value.split())[:limit]
    return ""


async def describe_frame(endpoint, key, image, *, transport=None):
    if not ENDPOINT.fullmatch(endpoint) or not 0 < len(image) <= MAX_IMAGE_BYTES:
        raise AzureVisionError("Invalid Azure Vision endpoint or image.")
    async with httpx.AsyncClient(
        timeout=12, follow_redirects=False, trust_env=False, transport=transport,
    ) as client:
        try:
            response = await client.post(
                endpoint.rstrip("/") + "/computervision/imageanalysis:analyze",
                params={
                    "api-version": "2024-02-01", "overload": "stream",
                    "features": "caption,objects", "language": "en", "gender-neutral-caption": "true",
                },
                headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/octet-stream"},
                content=image,
            )
            if response.status_code == 429:
                raise Throttled(response)
            response.raise_for_status()
            data = response.json()
            caption = _label(data.get("captionResult", {}), "text", 400)
            if not caption:
                raise AzureVisionError("Azure Vision could not describe this image confidently.")
            objects = []
            for detected in data.get("objectsResult", {}).get("values", []):
                for tag in detected.get("tags", []):
                    label = _label(tag, "name", 45)
                    if label and label not in objects:
                        objects.append(label)
                        if len(objects) == 5:
                            return caption, objects
            return caption, objects
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            raise AzureVisionError("Azure Vision is unavailable or returned an invalid result.") from exc
