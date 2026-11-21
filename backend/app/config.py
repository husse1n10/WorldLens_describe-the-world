import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .azure_read import ENDPOINT


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    database_url: SecretStr
    auth_mode: Literal["legacy", "accounts"] = "legacy"
    allow_account_signup: bool = False
    app_token: SecretStr = SecretStr("")
    media_dir: Path = Path("media")
    audit_dir: Path = Path("logs")
    temp_retention_hours: int = 24
    ai_mode: str = "demo"
    model_cache: Path = Path("models-cache")
    local_vision_model: str = "HuggingFaceTB/SmolVLM-500M-Instruct"
    clip_model: str = "openai/clip-vit-base-patch32"
    hf_space: str = ""
    hf_token: SecretStr = SecretStr("")
    capture_retention_minutes: int = 15
    max_session_frames: int = 300
    sample_interval_seconds: float = 4.0
    inference_threads: int = 4
    arabic_text_enabled: bool = False
    azure_read_endpoint: str = ""
    azure_read_key: SecretStr = SecretStr("")
    azure_read_monthly_limit: int = Field(default=300, ge=0)
    azure_vision_monthly_limit: int = Field(default=300, ge=0)
    azure_user_monthly_limit: int = Field(default=100, ge=0)
    piper_sign_dir: Path | None = None
    chirp_project_id: str = ""
    chirp_credentials_file: Path | None = None
    chirp_speaker: Literal["Achernar", "Aoede", "Charon"] = "Achernar"
    chirp_monthly_limit: int = Field(default=900_000, ge=0, le=1_000_000)
    webrtc_turn_host: str = ""
    webrtc_turn_secret: SecretStr = SecretStr("")
    azure_vision_endpoint: str = ""
    azure_vision_key: SecretStr = SecretStr("")
    object_detection_enabled: bool = True
    image_enhancement_enabled: bool = True
    auto_initialize: bool = False
    vlm_base_url: str = ""
    vlm_api_key: SecretStr = SecretStr("")
    vlm_model: str = ""
    vlm_revision: str = "unrecorded"
    vlm_json_mode: bool = False
    provider_timeout_seconds: int = 90
    stt_base_url: str = ""
    stt_api_key: SecretStr = SecretStr("")
    stt_model: str = ""
    tts_base_url: str = ""
    tts_api_key: SecretStr = SecretStr("")
    tts_model: str = ""
    tts_voice: str = "af_heart"
    tts_voice_en: str = ""
    tts_voice_ar: str = ""
    tts_voice_fr: str = ""

    @model_validator(mode="after")
    def check(self):
        if not self.database_url.get_secret_value().startswith(("mysql+mysqlconnector://", "sqlite:///")):
            raise ValueError("Use MySQL with mysqlconnector or a local SQLite file.")
        token = self.app_token.get_secret_value()
        if self.auth_mode == "legacy" and (
            len(token) < 32 or not token.isascii() or any(c.isspace() for c in token)
        ):
            raise ValueError("Generate an APP_TOKEN with python scripts/setup_env.py")
        if self.ai_mode not in ("demo", "remote", "local", "hf_space"):
            raise ValueError("AI_MODE must be demo, local, hf_space or remote")
        turn_secret = self.webrtc_turn_secret.get_secret_value()
        if (self.webrtc_turn_host or turn_secret) and not (
            re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?", self.webrtc_turn_host)
            and re.fullmatch(r"[a-f0-9]{64}", turn_secret)
        ):
            raise ValueError("Set a TURN hostname and a 64-character hex shared secret together.")
        for name, endpoint, secret in (
            ("Azure Read", self.azure_read_endpoint, self.azure_read_key),
            ("Azure Vision", self.azure_vision_endpoint, self.azure_vision_key),
        ):
            azure_key = secret.get_secret_value()
            if (endpoint or azure_key) and (
                self.ai_mode != "local" or not ENDPOINT.fullmatch(endpoint)
                or not azure_key or not azure_key.isascii() or any(c.isspace() for c in azure_key)
            ):
                raise ValueError(f"{name} requires AI_MODE=local and its resource endpoint and key.")
        if self.ai_mode == "hf_space" and (self.hf_space.count("/") != 1 or ":" in self.hf_space):
            raise ValueError("HF_SPACE must be your Hugging Face owner/space name.")
        if not 1 <= self.capture_retention_minutes <= 1440 or not 1 <= self.max_session_frames <= 5000:
            raise ValueError("Invalid rolling memory limits")
        if not 1 <= self.sample_interval_seconds <= 120 or not 1 <= self.inference_threads <= 16:
            raise ValueError("Invalid sampling interval or CPU thread count")
        if self.ai_mode == "remote" and not (self.vlm_base_url and self.vlm_model):
            raise ValueError("Remote mode requires VLM_BASE_URL and VLM_MODEL")
        if not 10 <= self.provider_timeout_seconds <= 180 or not 1 <= self.temp_retention_hours <= 168:
            raise ValueError("Invalid timeout or retention period")
        for url in (self.vlm_base_url, self.stt_base_url, self.tts_base_url):
            if not url:
                continue
            parsed = urlsplit(url)
            try:
                valid_port = parsed.port is None or 0 < parsed.port <= 65535
            except ValueError:
                valid_port = False
            if (
                not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
                or not valid_port
                or any(c.isspace() for c in url)
                or not (
                    parsed.scheme == "https"
                    or (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1"))
                )
            ):
                raise ValueError(
                    "Use HTTPS model URLs without credentials, queries or fragments; HTTP is loopback only"
                )
        for value in (
            self.vlm_model,
            self.vlm_revision,
            self.stt_model,
            self.tts_model,
            self.tts_voice,
            self.tts_voice_en,
            self.tts_voice_ar,
            self.tts_voice_fr,
        ):
            if len(value) > 200:
                raise ValueError("Model identifiers must be at most 200 characters")
        return self
