"""Run-scoped benchmark configuration; no mutation of production configuration."""

from dataclasses import dataclass, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "outputs"
CACHE = ROOT / "cache"
REFERENCES = ROOT / "references"


@dataclass(frozen=True)
class PDFConfiguration:
    reading_order: str = "columns-v1"
    ocr: bool = True
    ocr_language: str = "eng"
    ocr_dpi: int = 200
    min_native_characters: int = 80
    min_image_area_ratio: float = 0.04
    max_pdf_pages: int = 1000

    def __post_init__(self):
        if self.reading_order != "columns-v1":
            raise ValueError("Unsupported PDF reading-order configuration.")
        if self.ocr_dpi < 72 or not 0 < self.min_image_area_ratio <= 1:
            raise ValueError("Invalid OCR DPI or image-area threshold.")
        if self.min_native_characters < 0:
            raise ValueError("Native text threshold cannot be negative.")


@dataclass(frozen=True)
class ModelParameters:
    reasoning_effort: str | None = None
    temperature: float | None = None
    max_output_tokens: int = 16000
    timeout_seconds: float = 600.0
    attempts: int = 2
    max_split_depth: int = 3
    endpoint: str = "responses"

    def __post_init__(self):
        if self.endpoint != "responses":
            raise ValueError("This benchmark requires Responses structured outputs, as production does.")
        if self.attempts < 1 or self.max_output_tokens < 1 or self.timeout_seconds <= 0:
            raise ValueError("Attempts, output limit, and timeout must be positive.")
        if self.max_split_depth < 0:
            raise ValueError("Split depth cannot be negative.")

    def snapshot(self):
        return {**asdict(self), "omitted_parameters": {
            "reasoning_effort": "API default" if self.reasoning_effort is None else None,
            "temperature": "API default" if self.temperature is None else None,
        }, "service_tier": "default", "store": False, "sdk_retries": 0}
