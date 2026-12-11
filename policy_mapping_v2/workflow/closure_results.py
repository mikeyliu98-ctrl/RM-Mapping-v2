"""Keep adjudicated rows when the controlled workflow exhausts its audit budget."""


class OmissionLimitReached(RuntimeError):
    def __init__(self, reason, mapping, audits, chunks):
        super().__init__(reason)
        self.mapping = mapping
        self.audits = audits
        self.chunks = chunks

    def partial_row(self, pipeline, dump_mapping):
        pipeline._finalize_record_counts(self.mapping)
        record = self.mapping.extraction.runtime.record
        record.omission_audit_complete = False
        record.failure_reason = str(self)
        return {
            "status": "partial",
            "mapping": dump_mapping(self.mapping),
            "omission_audits": [item.model_dump(mode="json") for item in self.audits],
            "chunk_audit": [item.model_dump(mode="json") for item in self.chunks],
            "error": str(self),
            "omission_closure_unproven": True,
        }


def changed_page_chunks(runtime, before, after):
    """Select primary chunks for changed candidate facts and unresolved pages."""
    old = {row["candidate_id"]: row for row in before}
    new = {row["candidate_id"]: row for row in after}
    affected = {
        page for key in old.keys() | new.keys() if old.get(key) != new.get(key)
        for row in (old.get(key), new.get(key)) if row for page in row["page_ids"]
    }
    covered_target_pages = {
        page for row in after if row["candidate_type"] == "policy_target"
        and (row.get("validation") or {}).get("validated_outcome") not in {None, "EXCLUDE"}
        for page in row["page_ids"]
    }
    from policy_mapping_v2.extraction.table_context import header_links
    for unit in runtime.snapshot.units:
        if (unit.metadata.get("extraction_status") in {"partial", "unreadable", "failed"}
                or (header_links(unit.metadata) and unit.unit_id not in covered_target_pages)):
            affected.add(unit.unit_id)
    return [chunk for chunk in runtime.chunks if affected.intersection(chunk.primary_unit_ids)]
