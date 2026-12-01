from datetime import timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

ShortText = Annotated[str, Field(max_length=500)]
Language = Literal["en", "ar", "fr"]
Position = Literal["left", "center", "right", "unknown"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ScanOptions(StrictModel):
    language: Language = "en"
    mode: Literal["describe", "read", "find"] = "describe"
    target: str = Field(default="", max_length=80)
    traffic_signals: bool = False

    @model_validator(mode="after")
    def validate_target(self):
        self.target = self.target.strip()
        if self.mode == "find" and not self.target:
            raise ValueError("Name the object to find.")
        if self.mode != "find" and self.target:
            raise ValueError("An object target is only valid in Find mode.")
        return self


class Finding(StrictModel):
    category: Literal[
        "obstacle",
        "stairs",
        "step",
        "ramp",
        "curb",
        "door",
        "restriction_sign",
        "warning_sign",
        "entrance",
        "room",
        "elevator",
        "button",
        "seat",
        "person",
        "animal",
        "object",
        "product",
        "traffic_signal",
    ]
    label: str = Field(min_length=1, max_length=120)
    position: Position = "unknown"
    detail: str = Field(default="", max_length=300)
    evidence: str = Field(min_length=1, max_length=300)
    uncertain: bool = True
    state: Literal[
        "unknown",
        "open",
        "closed",
        "partly_open",
        "ascending",
        "descending",
        "red",
        "amber",
        "green",
        "walk",
        "dont_walk",
    ] = "unknown"
    handle_position: Position = "unknown"
    signal_type: Literal["unknown", "pedestrian", "vehicle"] = "unknown"

    @model_validator(mode="after")
    def validate_state(self):
        states = {
            "door": {"unknown", "open", "closed", "partly_open"},
            "stairs": {"unknown", "ascending", "descending"},
            "step": {"unknown", "ascending", "descending"},
            "ramp": {"unknown", "ascending", "descending"},
            "traffic_signal": {"unknown", "red", "amber", "green", "walk", "dont_walk"},
        }
        if self.state not in states.get(self.category, {"unknown"}):
            raise ValueError("State does not match the finding category.")
        if self.category != "door" and self.handle_position != "unknown":
            raise ValueError("Handle position is only valid for doors.")
        if self.category != "traffic_signal" and self.signal_type != "unknown":
            raise ValueError("Signal type is only valid for traffic signals.")
        return self


class ImageQuality(StrictModel):
    issues: list[Literal["dark", "blurred", "glare", "obstructed", "poor_framing"]] = Field(
        default_factory=list, max_length=5
    )


class FindResult(StrictModel):
    status: Literal["not_requested", "found", "not_seen", "uncertain"] = "not_requested"
    detail: str = Field(default="", max_length=400)
    positions: list[Position] = Field(default_factory=list, max_length=10)
    evidence_source: Literal['none', 'vision', 'detector', 'text_region'] = 'none'


class Observation(StrictModel):
    label: str = Field(min_length=1, max_length=120)
    position: Literal["left", "center", "right", "unknown"] = "unknown"
    detail: str = Field(default="", max_length=300)
    source: Literal['unverified_caption', 'yolox'] = 'unverified_caption'
    source_label: str = Field(default='', max_length=120)
    score: FiniteFloat | None = Field(default=None, ge=0, le=1, description='Model score, not a calibrated probability')
    box: list[FiniteFloat] = Field(default_factory=list, max_length=4)
    model_revision: str = Field(default='', max_length=100)

    @model_validator(mode='after')
    def valid_evidence(self):
        if self.source == 'yolox':
            if (len(self.box) != 4 or self.score is None or not self.source_label or not self.model_revision
                    or not 0 <= self.box[0] < self.box[2] <= 1 or not 0 <= self.box[1] < self.box[3] <= 1):
                raise ValueError('Detector observations require normalized bounds, score, label and model revision.')
        elif self.box or self.score is not None or self.model_revision:
            raise ValueError('Caption-only labels cannot claim detector evidence.')
        return self


class ImageProcessing(StrictModel):
    profile: str = Field(default='original', max_length=60)
    steps: list[Literal['gamma', 'local_contrast', 'unsharp']] = Field(default_factory=list, max_length=3)
    brightness_before: FiniteFloat | None = Field(default=None, ge=0, le=255)
    brightness_after: FiniteFloat | None = Field(default=None, ge=0, le=255)
    sharpness_before: FiniteFloat | None = Field(default=None, ge=0)
    sharpness_after: FiniteFloat | None = Field(default=None, ge=0)
    source_unchanged: bool = True


class Sign(StrictModel):
    text: str = Field(default="", max_length=300)
    meaning: str = Field(min_length=1, max_length=300)
    restriction: bool = False
    uncertain: bool = True


class OcrRegion(StrictModel):
    text: str = Field(min_length=1, max_length=500)
    score: FiniteFloat = Field(ge=0, le=1, description="OCR engine score, not a calibrated probability")
    box: list[Annotated[list[FiniteFloat], Field(min_length=2, max_length=2)]] = Field(min_length=4, max_length=4)
    engine: Literal["rapidocr-onnxruntime", "rapidocr", "rapidocr-arabic"] = "rapidocr-onnxruntime"
    engine_version: str = Field(max_length=50)
    model_revision: str = Field(default="", max_length=100)


class OcrRectification(StrictModel):
    width: int = Field(ge=32, le=1280)
    height: int = Field(ge=32, le=1280)
    inverse: list[FiniteFloat] = Field(min_length=9, max_length=9, description="Row-major homography from corrected pixels to source pixels")


class TextTranslation(StrictModel):
    source_text: str = Field(min_length=1, max_length=500)
    english: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=500)
    language: Literal["en", "fr"]
    model_revision: str = Field(max_length=100)


class SceneResult(StrictModel):
    description: str = Field(min_length=1, max_length=2400)
    objects: list[Observation] = Field(default_factory=list, max_length=40)
    readable_text: list[ShortText] = Field(default_factory=list, max_length=30)
    ocr_evidence: list[OcrRegion] = Field(default_factory=list, max_length=30)
    ocr_rectification: OcrRectification | None = None
    pipeline_revision: str = Field(default="", max_length=50)
    ocr_profile: str = Field(default="", max_length=100)
    text_translations: list[TextTranslation] = Field(default_factory=list, max_length=30)
    signs: list[Sign] = Field(default_factory=list, max_length=20)
    limitations: list[ShortText] = Field(default_factory=list, max_length=15)
    findings: list[Finding] = Field(default_factory=list, max_length=40)
    image_quality: ImageQuality = Field(default_factory=ImageQuality)
    find_result: FindResult = Field(default_factory=FindResult)
    image_processing: ImageProcessing = Field(default_factory=ImageProcessing)
    object_detection_status: Literal['disabled', 'completed', 'unavailable'] = 'disabled'


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    saved: bool = Field(strict=True)


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: UUID | None = None
    session_id: UUID | None = None
    question: str = Field(min_length=1, max_length=1000)
    language: Language = "en"
    recent_seconds: int = Field(default=300, ge=10, le=86400)
    live_camera: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.analysis_id) == bool(self.session_id):
            raise ValueError("Supply exactly one analysis_id or session_id.")
        return self


class AzureImageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID
    language: Literal["en", "fr"] = "en"


class ConsentRequest(BaseModel):
    decision: Literal["allow", "deny"]
    cloud_allowed: bool = False
    admin_view_allowed: bool = Field(default=False, strict=True)
    version: Literal[
        "2026-10-v1", "2026-11-azure-read-v1", "2026-11-azure-sign-v1", "2026-11-azure-vision-v1",
        "2026-11-azure-question-v1",
    ] = "2026-10-v1"


class WebRTCOffer(BaseModel):
    sdp: str = Field(min_length=1, max_length=100000)
    type: Literal["offer"] = "offer"
    role: Literal["publisher", "viewer", "admin_audio"] = "publisher"
    share_question_audio: bool = Field(default=False, strict=True)
    receive_admin_audio: bool = Field(default=False, strict=True)
    options: ScanOptions = Field(default_factory=ScanOptions)


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: UUID | None = None
    question_id: UUID | None = None
    language: Language = "en"
    style: Literal["brief", "full", "alerts"] = "full"
    exclude_fingerprints: list[Annotated[str, Field(pattern=r"^[a-f0-9]{20}$")]] = Field(
        default_factory=list, max_length=100
    )


def iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None
