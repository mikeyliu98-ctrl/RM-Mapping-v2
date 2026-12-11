"""Run-local content settings; never modify production configuration."""

from dataclasses import asdict, dataclass
from pathlib import Path

# Reuse the existing benchmark's explicit API defaults and parameter snapshot.
from policy_mapping_v2.model_catalog.config import ModelParameters as SharedModelParameters

from policy_mapping_v2.paths import CACHE as _CACHE, OUTPUTS as _OUTPUTS

ROOT = Path(__file__).resolve().parent
RUNS = _OUTPUTS
CACHE = _CACHE / "pdf_content"
MAX_PAGE_CONCURRENCY = 100
DEFAULT_PREPARATION_WORKERS = 10
DEFAULT_MODEL_ID = "gpt-6-luna"
DEFAULT_CLAUDE_MODEL_ID = "claude-haiku-5-5"
DEFAULT_EXTRACTION_EFFORT = "low"
DEFAULT_AUDIT_EFFORT = "high"
DEFAULT_AUDIT_TIMEOUT_SECONDS = 180
DEFAULT_AUDIT_ATTEMPTS = 1


@dataclass(frozen=True)
class ModelParameters(SharedModelParameters):
    # Every case must keep the same per-page request; adaptive splitting is disabled.
    max_split_depth: int = 0
    max_output_tokens: int = 32000
    cache_strategy: str = "implicit"
    provider: str = "openai"
    claude_workspace_id: str | None = None

    def __post_init__(self):
        if self.provider not in {"openai", "claude"}:
            raise ValueError("Choose OpenAI or Claude")
        if self.provider == "openai":
            super().__post_init__()
            if self.claude_workspace_id is not None:
                raise ValueError("Claude workspace settings require the Claude provider")
        else:
            if self.endpoint not in {"responses", "messages"}:
                raise ValueError("Claude requires the Messages endpoint")
            object.__setattr__(self, "endpoint", "messages")
            if self.attempts < 1 or self.max_output_tokens < 1 or self.timeout_seconds <= 0:
                raise ValueError("Attempts, output limit, and timeout must be positive")
            if self.temperature is not None:
                raise ValueError("Claude API 2026-10-21 does not support temperature")
            if self.reasoning_effort not in {None, "low", "medium", "high", "xhigh", "max"}:
                raise ValueError("Unsupported Claude effort")
            if self.cache_strategy != "implicit":
                raise ValueError("OpenAI explicit cache settings cannot be sent to Claude")
            if self.claude_workspace_id is not None and not self.claude_workspace_id.startswith("wrkspc_"):
                raise ValueError("Claude workspace ID must begin with wrkspc_")
        if self.max_split_depth != 0:
            raise ValueError("Content benchmark uses identical page requests without adaptive splitting")
        if self.cache_strategy not in {"implicit", "shared_prefix"}:
            raise ValueError("Unsupported prompt cache strategy")

    def snapshot(self):
        snapshot = super().snapshot()
        # Absence means the historical implicit API default. Keep old signed
        # source-review contracts byte-for-byte compatible; explicit cache
        # behavior is an experiment change and must be recorded.
        if self.cache_strategy == "implicit":
            snapshot.pop("cache_strategy")
        if self.provider == "openai":
            snapshot.pop("provider")
        else:
            snapshot.pop("store")
            snapshot["service_tier"] = "standard_only"
            snapshot["api_version"] = "2026-10-21"
            snapshot["omitted_parameters"]["temperature"] = "Unsupported by Claude API; omitted"
        if self.claude_workspace_id is None:
            snapshot.pop("claude_workspace_id")
        return snapshot


@dataclass(frozen=True)
class PreparationConfiguration:
    content_rules_version: int = 2
    visual_content_policy: str = "text_and_chart_tables"
    input_mode: str = "hybrid"
    image_detail: str = "high"
    render_dpi: int = 180
    max_render_pixels: int = 20_000_000
    ocr: bool = True
    ocr_language: str = "eng"
    ocr_dpi: int = 200
    min_native_characters: int = 80
    min_image_area_ratio: float = 0.04
    max_pdf_pages: int = 1000
    estimate_chart_values: bool = False
    send_detail_crops: bool = True
    detail_dpi: int = 300
    max_detail_crops: int = 8
    max_detail_pixels: int = 4_000_000
    ocr_tessdata: str | None = None
    visual_ocr: bool = True
    visual_ocr_dpi: int = 400
    max_visual_regions: int = 12
    max_visual_pixels: int = 4_000_000
    preparation_workers: int = 1
    source_comparison_version: int = 2
    image_selection_strategy: str = "all"

    def __post_init__(self):
        if self.image_selection_strategy not in {"all", "selective"}:
            raise ValueError("Unsupported image selection strategy")
        if type(self.source_comparison_version) is not int or self.source_comparison_version not in {1, 2, 3}:
            raise ValueError("Unsupported source comparison version")
        if type(self.preparation_workers) is not int or not 1 <= self.preparation_workers <= 10:
            raise ValueError("Local preparation workers must be between 1 and 10")
        if type(self.content_rules_version) is not int or self.content_rules_version not in {1, 2, 3, 4, 5}:
            raise ValueError("Unsupported content rules version")
        if self.visual_content_policy not in {"all_content", "text_and_chart_tables"}:
            raise ValueError("Unsupported visual content policy")
        if self.input_mode not in {"hybrid", "page_images", "native_ocr", "original_pdf"}:
            raise ValueError("Unsupported input mode")
        if self.image_detail not in {"low", "high", "auto"}:
            raise ValueError("Unsupported image detail")
        if not (72 <= self.render_dpi <= 600 and 72 <= self.ocr_dpi <= 600):
            raise ValueError("DPI must be between 72 and 600")
        if self.max_pdf_pages < 1 or self.max_render_pixels < 1 or self.min_native_characters < 0:
            raise ValueError("Invalid page, pixel or character limits")
        if not 0 < self.min_image_area_ratio <= 1 or not self.ocr_language.strip():
            raise ValueError("Invalid OCR configuration")
        if not 72 <= self.detail_dpi <= 600 or not 0 <= self.max_detail_crops <= 24 or self.max_detail_pixels < 1:
            raise ValueError("Invalid detail crop limits")
        if not 72 <= self.visual_ocr_dpi <= 600 or not 0 <= self.max_visual_regions <= 24 or self.max_visual_pixels < 1:
            raise ValueError("Invalid targeted visual OCR limits")

    def snapshot(self):
        return asdict(self)

    @classmethod
    def from_snapshot(cls, snapshot):
        # Older runs had a different extraction task. Resuming cannot silently
        # exclude their pictures/captions or change their frozen instructions.
        return cls(**{"visual_content_policy": "all_content", "content_rules_version": 1,
            "source_comparison_version": 1, **snapshot})
