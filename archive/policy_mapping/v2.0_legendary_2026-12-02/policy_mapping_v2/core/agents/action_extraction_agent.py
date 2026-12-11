"""Agent 1: page/section-chunk policy-action extraction."""

from policy_mapping_v2.core.agents.base import BaseAgent
from policy_mapping_v2.core.audit_logging import PipelineAuditLogger
from policy_mapping_v2.core.config import ACTION_EXTRACTION_MODEL, ACTION_EXTRACTION_REASONING_EFFORT
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.document_processing.payloads import build_chunk_input
from policy_mapping_v2.core.schemas import ChunkActionExtractionOutput


class PolicyActionExtractionAgent(BaseAgent):
    def __init__(
        self,
        *,
        api_key: str,
        model: str = ACTION_EXTRACTION_MODEL,
        reasoning_effort: str = ACTION_EXTRACTION_REASONING_EFFORT,
        audit_logger: PipelineAuditLogger | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            reasoning_effort=reasoning_effort,
            agent_name="action_extraction",
            audit_logger=audit_logger,
        )

    def run(
        self,
        *,
        chunk: DocumentChunk,
        country: str,
        source_filename: str,
        official_title: str = "",
        year: str = "",
        publisher: str = "",
        zero_row_challenge: bool = False,
    ) -> ChunkActionExtractionOutput:
        mode = "SECOND EXCLUSION AUDIT" if zero_row_challenge else "SYSTEMATIC CANDIDATE SEARCH"
        task = (
            f"Mode: {mode}\nCountry: {country}\nSource filename: {source_filename}\n"
            f"Current document-title fallback (not authoritative metadata): {official_title or source_filename}\n"
            f"Current year fallback: {year}\n"
            f"Current publisher fallback: {publisher}\n"
            "Metadata rule: return a title, year, or publisher only when it is explicitly visible on "
            "the supplied pages; otherwise return an empty string. Do not derive metadata from the "
            "filename or copy a fallback that is not visible. Never use placeholders such as 'not "
            "stated', 'unknown', 'N/A', or 'null'.\n"
            "Evidence rule: evidence_span must be one contiguous, exact source span. Do not join a "
            "section introduction to a distant bullet or omit intervening text. For tables, preserve "
            "the exact cell text and use pipes only to show cell boundaries.\n"
            "Terminology rule: when terminology_check_required is true, cite the supplied page IDs "
            "that provide the same-document context; do not leave document_context_page_ids empty.\n"
            f"Extract from primary PDF pages only for {chunk.chunk_id}. Return every qualifying atomic action, "
            "record every plausible rejected action with a specific error code, and return the exact assigned, "
            "processed, and failed-or-unresolved page-ID sets required by the v2.6 completion contract."
        )
        return self.structured_call(
            input_items=build_chunk_input(chunk=chunk, task_text=task),
            output_model=ChunkActionExtractionOutput,
            audit_context={
                "pipeline_stage": "agent_1_action_extraction",
                "operating_mode": mode,
                "source_id": chunk.source_id,
                "document_name": source_filename,
                "page_ids": chunk.primary_unit_ids,
                "state_before": {
                    "chunk_id": chunk.chunk_id,
                    "assigned_page_ids": chunk.primary_unit_ids,
                    "document_metadata": {
                        "country": country,
                        "official_title": official_title,
                        "year": year,
                        "publisher": publisher,
                    },
                },
            },
        )
