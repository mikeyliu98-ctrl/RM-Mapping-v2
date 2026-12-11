"""Shared strict response schema and authoritative document envelope."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import SCHEMA_VERSION


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BoundingBox(StrictModel):
    x0: float
    y0: float
    x1: float
    y1: float

    @model_validator(mode="after")
    def valid_box(self):
        if not all(math.isfinite(v) for v in (self.x0, self.y0, self.x1, self.y1)):
            raise ValueError("Bounding box must be finite")
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("Bounding box must have positive area")
        return self


class TableCell(StrictModel):
    row: int = Field(ge=0)
    column: int = Field(ge=0)
    text: str
    row_span: int = Field(ge=1)
    column_span: int = Field(ge=1)
    is_header: bool
    bbox: BoundingBox | None
    uncertainty_notes: list[str]


class Table(StrictModel):
    row_count: int = Field(ge=1)
    column_count: int = Field(ge=1)
    cells: list[TableCell]
    uncertainty_notes: list[str]

    @model_validator(mode="after")
    def valid_cells(self):
        occupied = set()
        for cell in self.cells:
            if cell.row + cell.row_span > self.row_count or cell.column + cell.column_span > self.column_count:
                raise ValueError("Cell span is outside the table")
            for row in range(cell.row, cell.row + cell.row_span):
                for col in range(cell.column, cell.column + cell.column_span):
                    if (row, col) in occupied:
                        raise ValueError("Overlapping table cells")
                    occupied.add((row, col))
        return self


class ContentBlock(StrictModel):
    block_id: str = Field(min_length=1)
    pdf_page_number: int = Field(ge=1)
    block_type: Literal["title", "heading", "paragraph", "list", "table", "caption", "header",
        "footer", "footnote", "page_label", "image", "diagram", "chart", "unreadable", "other"]
    reading_order: int = Field(ge=0)
    text: str
    heading_level: int | None = Field(ge=1, le=6)
    list_items: list[str]
    bbox: BoundingBox | None
    source_region_ids: list[str]
    extraction_method: Literal["native_text", "ocr", "vision", "mixed", "unavailable"]
    uncertainty_notes: list[str]
    source_image_ref: str | None
    visual_extraction_notes: str | None
    # This field is separate from verbatim text. Disabled in the default experiment.
    estimated_chart_values: list[str]
    table: Table | None

    @model_validator(mode="after")
    def table_type(self):
        if (self.block_type == "table") != (self.table is not None):
            raise ValueError("Only table blocks must carry structured table cells")
        return self


class PageExtraction(StrictModel):
    schema_version: Literal["pdf-content-v1"]
    pdf_page_number: int = Field(ge=1)
    printed_page_label: str | None
    status: Literal["complete", "partial", "unreadable", "failed"]
    blocks: list[ContentBlock]
    uncertainty_notes: list[str]

    @model_validator(mode="after")
    def page_contract(self):
        if any(b.pdf_page_number != self.pdf_page_number for b in self.blocks):
            raise ValueError("Block page number differs from its containing PDF page")
        if len({b.block_id for b in self.blocks}) != len(self.blocks):
            raise ValueError("Duplicate block IDs")
        if sorted(b.reading_order for b in self.blocks) != list(range(len(self.blocks))):
            raise ValueError("Reading positions must be unique and contiguous from zero")
        return self


class DocumentContent(StrictModel):
    schema_version: Literal["pdf-content-v1"]
    document_id: str
    filename: str
    pdf_sha256: str
    total_pdf_pages: int = Field(ge=1)
    bbox_coordinate_system: str
    pages: list[PageExtraction]

    @model_validator(mode="after")
    def pages_valid(self):
        numbers = [p.pdf_page_number for p in self.pages]
        if len(set(numbers)) != len(numbers) or any(n > self.total_pdf_pages for n in numbers):
            raise ValueError("Duplicate or out-of-range document pages")
        ids = [b.block_id for p in self.pages for b in p.blocks]
        if len(ids) != len(set(ids)):
            raise ValueError("Document block IDs must be globally unique")
        return self


def schema_snapshot():
    from openai.lib._pydantic import to_strict_json_schema
    return {"version": SCHEMA_VERSION, "response_schema": to_strict_json_schema(PageExtraction),
        "document_schema": DocumentContent.model_json_schema()}
