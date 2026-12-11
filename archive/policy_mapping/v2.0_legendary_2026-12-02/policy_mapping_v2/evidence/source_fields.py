"""Bind document years and comparable target quantities to the original PDF."""

from decimal import Decimal
from pathlib import Path
import re

from policy_mapping_v2.core.deterministic_validator import normalize_text

from policy_mapping_v2.workflow.storage import file_digest
from policy_mapping_v2.extraction.table_context import _scaled_count


YEAR = r"(?:19|20)\d{2}"
PERIOD = re.compile(rf"\b({YEAR})\s*[-–—/]\s*({YEAR})\b")
ISSUED = re.compile(rf"\b(?:published|issued|adopted|approved)(?:\s+(?:on|in))?\s*[:,-]?\s*({YEAR})\b",
                    re.IGNORECASE)
SCALE = re.compile(r"^(?:in\s+)?(thousand|million|billion|trillion)\s+(.+)$", re.IGNORECASE)
EXPLICIT_SCALE = re.compile(r"\b(?:thousand|million|billion|trillion|millon|billon)s?\b", re.IGNORECASE)
PERCENT = re.compile(r"%|\bpercent(?:age)?\b", re.IGNORECASE)
MULTIPLIERS = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000, "trillion": 1_000_000_000_000}


def _cover_year(runtime):
    source = getattr(runtime.snapshot, "authoritative_pdf_path", None)
    title = getattr(runtime.record, "complete_official_title", "")
    if not source or not title or not Path(source).is_file() or Path(source).suffix.lower() != ".pdf":
        return None
    if file_digest(source) != runtime.record.authoritative_pdf_sha256:
        raise ValueError("Original PDF changed before publication-year verification")
    import pymupdf

    with pymupdf.open(source) as pdf:
        page = pdf[0]
        text = page.get_text()
        base_title = PERIOD.split(title, maxsplit=1)[0].strip(" (")
        if len(base_title.split()) < 3 or normalize_text(base_title) not in normalize_text(text):
            return None
        years = set(ISSUED.findall(text))
        if len(years) == 1:
            return next(iter(years)), "explicit publication or adoption statement on the cover"
        horizon = PERIOD.search(title)
        if not horizon:
            return None
        margins = [block[4] for block in page.get_text("blocks")
                   if block[1] >= page.rect.height * .75 or block[3] <= page.rect.height * .18]
        standalone = {line.strip() for block in margins for line in block.splitlines()
                      if re.fullmatch(YEAR, line.strip())}
        if not years and standalone == {horizon[1]}:
            return horizon[1], "standalone cover year corroborated by the printed strategy period"
        return "", "verified title period with no unambiguous publication or adoption year on the cover"
    return None


def bind_publication_year(runtime, candidates, logger):
    if not candidates or not runtime.snapshot.units:
        return
    cover = runtime.snapshot.units[0]
    if cover.page_number != 1:
        return
    if "verified_publication_year" not in cover.metadata:
        year, basis = _cover_year(runtime) or ("", "")
        cover.metadata.update(verified_publication_year=year, publication_year_basis=basis)
    year = cover.metadata["verified_publication_year"]
    if not cover.metadata["publication_year_basis"]:
        return
    record = runtime.record
    previous_year = record.year
    horizon = PERIOD.search(record.complete_official_title)

    def is_title_period(value):
        period = PERIOD.fullmatch(value)
        return horizon and period and horizon.groups() == period.groups()

    if year or is_title_period(record.year):
        record.year = runtime.review.publication_or_adoption_year = year
    changes = []
    for candidate in candidates:
        if candidate.year == year or (candidate.year and not is_title_period(candidate.year)):
            continue
        changes.append({"candidate_id": candidate.candidate_id, "before": candidate.year, "after": year})
        candidate.year = year
    if changes or previous_year != year:
        logger.log_event(pipeline_stage="workflow_evidence", event_type="SOURCE_PUBLICATION_YEAR_BOUND",
            status="NORMALIZED", source_id=record.source_id, page_ids=[cover.unit_id],
            candidate_ids=[item["candidate_id"] for item in changes],
            summary="Bound publication or adoption year separately from the strategy period and target deadlines.",
            payload={"before": previous_year, "publication_year": year,
                     "basis": cover.metadata["publication_year_basis"], "changes": changes})


def _quantity(text):
    # The source quote remains unchanged. These common spellings name the same scale.
    text = re.sub(r"\b(m|b)illons?\b", r"\1illion", text or "", flags=re.IGNORECASE)
    text = re.sub(r"\b(million|billion|thousand|trillion)s\b", r"\1", text, flags=re.IGNORECASE)
    return _scaled_count(text)


def comparable_table_values(target, context):
    """Return verified base-unit values only for comparable absolute quantities."""
    if not context or context.get("baseline_warning") or PERCENT.search(target.units):
        return {}
    scale = SCALE.fullmatch(target.units.strip())
    if (scale is None or PERCENT.search(scale[2]) or not EXPLICIT_SCALE.search(context["target"])
            or EXPLICIT_SCALE.search(context.get("indicator", ""))):
        return {}
    source_target = _quantity(context["target"])
    source_baseline = _quantity(context.get("baseline"))
    factor = MULTIPLIERS[scale[1].casefold()]
    numeric_target = Decimal(str(target.target_numeric_value))
    if not source_target or numeric_target not in {source_target[1], source_target[1] / factor}:
        return {}
    updates = {"target_numeric_value": float(source_target[1]), "units": scale[2]}
    if target.baseline_value is not None:
        numeric_baseline = Decimal(str(target.baseline_value))
        if not source_baseline or numeric_baseline not in {*source_baseline, source_baseline[1] / factor}:
            return {}
        updates["baseline_value"] = float(source_baseline[1])
    return {key: value for key, value in updates.items() if getattr(target, key) != value}


def normalize_table_units(targets, contexts, logger):
    for target in targets:
        context = contexts.get(target.candidate_id)
        changes = comparable_table_values(target, context)
        if not changes:
            continue
        before = {key: getattr(target, key) for key in changes}
        for key, value in changes.items():
            setattr(target, key, value)
        logger.log_event(pipeline_stage="workflow_evidence", event_type="TABLE_QUANTITIES_SAME_UNIT",
            status="NORMALIZED", source_id=target.source_id, page_ids=target.source_unit_ids,
            candidate_ids=[target.candidate_id], summary="Aligned baseline and target to one verified absolute unit.",
            payload={"before": before, "after": changes, "source_table_commitment": context})
