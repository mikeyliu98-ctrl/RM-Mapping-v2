"""Deterministic evidence, duplicate, and final-row quality gates."""

from __future__ import annotations

import re
from collections import defaultdict

from policy_mapping_v2.core.knowledge_loader import roadmap_by_number
from policy_mapping_v2.core.schemas import (
    Alignment,
    CandidateType,
    ErrorCode,
    ExtractionValidationDecision,
    MatchOutcome,
    MappingValidationDecision,
    PolicyActionCandidate,
    PolicyActionRow,
    PolicyActionRowWithSecondary,
    SecondaryActionMatchDecision,
    PolicyTargetCandidate,
    PolicyTargetRow,
    ReviewDecision,
)


_SPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def normalize_text(value: str) -> str:
    return _SPACE_RE.sub(" ", value.casefold()).strip()


def original_evidence_part(evidence: str) -> str:
    marker = re.search(r"\bEnglish translation\s*:", evidence, flags=re.IGNORECASE)
    if marker:
        return evidence[:marker.start()].strip()
    return evidence.strip()


def evidence_is_verbatim(
    evidence: str,
    source_text: str,
    *,
    layout_sensitive: bool = False,
) -> bool:
    original = normalize_text(original_evidence_part(evidence))
    source = normalize_text(source_text)
    if bool(original) and original in source:
        return True

    # PDF table extractors often preserve cell text but replace the visual grid with
    # line breaks. Accept the agent's pipe-delimited rendering only on pages that the
    # reader independently marked as layout-sensitive, and only when every quoted
    # cell is still present verbatim. This does not relax paragraph evidence or allow
    # invented values.
    raw_original = original_evidence_part(evidence)
    if not layout_sensitive or "|" not in raw_original:
        return False
    cells = [
        normalize_text(cell)
        for cell in re.split(r"[|\n]+", raw_original)
        if normalize_text(cell)
    ]
    return len(cells) >= 3 and all(cell in source for cell in cells)


def validate_candidate_source(
    candidate: PolicyActionCandidate | PolicyTargetCandidate,
    unit_lookup,
) -> list[ErrorCode]:
    errors: list[ErrorCode] = []
    units = [unit_lookup.get(unit_id) for unit_id in candidate.source_unit_ids]
    if any(unit is None for unit in units):
        errors.append(ErrorCode.LOCATOR_MISMATCH)
        return errors
    combined = "\n".join(unit.text for unit in units if unit is not None)
    if not evidence_is_verbatim(
        candidate.evidence_quote,
        combined,
        layout_sensitive=any(unit.layout_sensitive for unit in units if unit is not None),
    ):
        errors.append(ErrorCode.NON_VERBATIM_QUOTE)
    locators = [unit.locator for unit in units if unit is not None]
    if not any(normalize_text(locator) in normalize_text(candidate.page_or_section) for locator in locators):
        errors.append(ErrorCode.LOCATOR_MISMATCH)
    if candidate.terminology_check_required:
        if not candidate.source_term or not candidate.source_language:
            errors.append(ErrorCode.TERMINOLOGY_CONTEXT_MISSING)
        if not candidate.document_context_page_ids:
            errors.append(ErrorCode.TERMINOLOGY_CONTEXT_MISSING)
        elif any(page_id not in unit_lookup for page_id in candidate.document_context_page_ids):
            errors.append(ErrorCode.TERMINOLOGY_CONTEXT_MISSING)
    return errors


def exact_candidate_fingerprint(candidate) -> tuple:
    """Fingerprint repeated rows within one source without comparing documents.

    Evidence location is intentionally excluded. The same atomic measure repeated
    in two places in one document is one row unless its mechanism, object, scale,
    beneficiary, deadline, or operative effect changes the normalized row fields.
    """
    if isinstance(candidate, PolicyActionCandidate):
        core = (
            normalize_text(candidate.policy_action),
            candidate.domain.value,
            candidate.instrument_type.value,
        )
    else:
        core = (
            normalize_text(candidate.target_description),
            normalize_text(candidate.target),
            candidate.target_numeric_value,
            normalize_text(candidate.units),
            candidate.by_when or "",
            candidate.baseline_value,
            candidate.baseline_year or "",
            candidate.target_context.value if candidate.target_context else "",
        )
    return (candidate.source_id, *core)


def remove_exact_same_source_duplicates(actions, targets, *, rank=None):
    kept_actions, kept_targets = [], []
    rejected = []
    for items, kept, candidate_type in (
        (actions, kept_actions, CandidateType.ACTION),
        (targets, kept_targets, CandidateType.TARGET),
    ):
        index_by_fingerprint = {}
        for item in items:
            fingerprint = exact_candidate_fingerprint(item)
            previous_index = index_by_fingerprint.get(fingerprint)
            if previous_index is None:
                index_by_fingerprint[fingerprint] = len(kept)
                kept.append(item)
                continue
            previous = kept[previous_index]
            previous_strength = (
                rank(previous) if rank else (),
                len(original_evidence_part(previous.evidence_quote)),
                -len(previous.page_or_section),
            )
            current_strength = (
                rank(item) if rank else (),
                len(original_evidence_part(item.evidence_quote)),
                -len(item.page_or_section),
            )
            if current_strength > previous_strength:
                kept[previous_index] = item
                rejected.append(
                    ExtractionValidationDecision(
                        candidate_id=previous.candidate_id,
                        candidate_type=candidate_type,
                        decision=ReviewDecision.REJECT,
                        validation_gates_passed=[],
                        error_codes=[ErrorCode.DUPLICATE_SAME_SOURCE],
                        duplicate_of_candidate_id=item.candidate_id,
                        explanation="Repeated same-source measure; a stronger verbatim occurrence was retained.",
                    )
                )
            else:
                rejected.append(
                    ExtractionValidationDecision(
                        candidate_id=item.candidate_id,
                        candidate_type=candidate_type,
                        decision=ReviewDecision.REJECT,
                        validation_gates_passed=[],
                        error_codes=[ErrorCode.DUPLICATE_SAME_SOURCE],
                        duplicate_of_candidate_id=previous.candidate_id,
                        explanation="Repeated same-source measure; the strongest occurrence was retained.",
                    )
                )
    return kept_actions, kept_targets, rejected


def apply_extraction_validations(actions, targets, decisions):
    action_map = {item.candidate_id: item for item in actions}
    target_map = {item.candidate_id: item for item in targets}
    accepted_actions, accepted_targets = [], []
    decision_map = {decision.candidate_id: decision for decision in decisions}
    for candidate_id, candidate in action_map.items():
        decision = decision_map.get(candidate_id)
        if not decision or decision.decision == ReviewDecision.REJECT:
            continue
        if decision.decision == ReviewDecision.REVISE:
            corrected = decision.corrected_action
            if corrected is None:
                continue
            candidate = PolicyActionCandidate(
                candidate_id=candidate.candidate_id,
                source_id=candidate.source_id,
                origin_chunk_id=candidate.origin_chunk_id,
                **corrected.model_dump(),
            )
        accepted_actions.append(candidate)
    for candidate_id, candidate in target_map.items():
        decision = decision_map.get(candidate_id)
        if not decision or decision.decision == ReviewDecision.REJECT:
            continue
        if decision.decision == ReviewDecision.REVISE:
            corrected = decision.corrected_target
            if corrected is None:
                continue
            candidate = PolicyTargetCandidate(
                candidate_id=candidate.candidate_id,
                source_id=candidate.source_id,
                origin_chunk_id=candidate.origin_chunk_id,
                **corrected.model_dump(),
            )
        accepted_targets.append(candidate)
    return accepted_actions, accepted_targets


def _mapping_decision_map(decisions):
    return {decision.candidate_id: decision for decision in decisions}


def _validated_mapping_map(decisions):
    return {decision.candidate_id: decision for decision in decisions}


def finalize_rows(
    *,
    country: str,
    actions: list[PolicyActionCandidate],
    targets: list[PolicyTargetCandidate],
    action_matches,
    target_matches,
    mapping_validations: list[MappingValidationDecision],
    roadmap=None,
):
    if roadmap is None:
        roadmap = roadmap_by_number()
    action_match_map = _mapping_decision_map(action_matches)
    target_match_map = _mapping_decision_map(target_matches)
    validation_map = _validated_mapping_map(mapping_validations)
    action_rows: list[PolicyActionRow] = []
    target_rows: list[PolicyTargetRow] = []

    for candidate in actions:
        initial = action_match_map.get(candidate.candidate_id)
        validation = validation_map.get(candidate.candidate_id)
        if not initial or not validation or validation.decision == ReviewDecision.REJECT:
            continue
        outcome = validation.validated_outcome
        number = validation.roadmap_action_number
        if outcome == MatchOutcome.EXCLUDE or not number or number not in roadmap:
            continue
        alignment = Alignment(outcome.value)
        rm = roadmap[number]
        # Only profiles whose matcher returns SecondaryActionMatchDecision
        # (general-v1 and later) export a second Action linkage.
        extra = {}
        row_model = PolicyActionRow
        if isinstance(initial, SecondaryActionMatchDecision):
            secondary = validation.second_roadmap_action_number
            if secondary and (secondary not in roadmap or secondary == number):
                secondary = None
            extra = {"second_Roadmap_Action_linkage": secondary}
            row_model = PolicyActionRowWithSecondary
        action_rows.append(
            row_model(
                **extra,
                country=country,
                domain=rm["domain"],
                links_to_which_Roadmap_Action=rm["roadmap_action_in_brief"],
                links_to_which_Roadmap_Action_number=number,
                policy_action=candidate.policy_action,
                year=candidate.year,
                policy_document=candidate.policy_document,
                page_or_section=candidate.page_or_section,
                publisher=candidate.publisher,
                instrument_type=candidate.instrument_type,
                evidence_quote=candidate.evidence_quote,
                alignment_with_roadmap=alignment,
                explanation=validation.explanation,
            )
        )

    for candidate in targets:
        initial = target_match_map.get(candidate.candidate_id)
        validation = validation_map.get(candidate.candidate_id)
        if not initial or not validation or validation.decision == ReviewDecision.REJECT:
            continue
        outcome = validation.validated_outcome
        number = validation.roadmap_action_number
        if outcome == MatchOutcome.EXCLUDE or not number or number not in roadmap:
            continue
        secondary = validation.second_roadmap_action_number
        if secondary and secondary not in roadmap:
            secondary = None
        alignment = Alignment(outcome.value)
        rm = roadmap[number]
        target_rows.append(
            PolicyTargetRow(
                country=country,
                domain=rm["domain"],
                links_to_which_Roadmap_Action=rm["roadmap_action_in_brief"],
                links_to_which_Roadmap_Action_number=number,
                second_Roadmap_Action_linkage=secondary,
                target_description=candidate.target_description,
                target=candidate.target,
                by_when=candidate.by_when,
                baseline_value=candidate.baseline_value,
                baseline_year=candidate.baseline_year,
                target_numeric_value=candidate.target_numeric_value,
                units=candidate.units,
                target_context=candidate.target_context,
                year=candidate.year,
                policy_document=candidate.policy_document,
                page_or_section=candidate.page_or_section,
                publisher=candidate.publisher,
                evidence_quote=candidate.evidence_quote,
                alignment_with_roadmap=alignment,
                explanation=validation.explanation,
            )
        )
    return action_rows, target_rows


def token_similarity(a: str, b: str) -> float:
    left = set(token.casefold() for token in _TOKEN_RE.findall(a))
    right = set(token.casefold() for token in _TOKEN_RE.findall(b))
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def annotate_cross_document_reaffirmations(action_rows, target_rows):
    relationships: dict[str, list[str]] = defaultdict(list)
    for rows, field in ((action_rows, "policy_action"), (target_rows, "target_description")):
        for index, row in enumerate(rows):
            text_a = getattr(row, field)
            for other in rows[index + 1:]:
                if row.policy_document == other.policy_document:
                    continue
                if row.links_to_which_Roadmap_Action_number != other.links_to_which_Roadmap_Action_number:
                    continue
                text_b = getattr(other, field)
                threshold = 0.64 if field == "policy_action" else 0.58
                if token_similarity(text_a, text_b) < threshold:
                    continue
                note_a = (
                    f"A materially similar commitment appears in {other.policy_document} ({other.year}). "
                    "Both rows are retained because they are supported by separate official documents."
                )
                note_b = (
                    f"A materially similar commitment appears in {row.policy_document} ({row.year}). "
                    "Both rows are retained because they are supported by separate official documents."
                )
                if note_a not in row.explanation:
                    row.explanation = f"{row.explanation} {note_a}".strip()
                if note_b not in other.explanation:
                    other.explanation = f"{other.explanation} {note_b}".strip()
                relationships[row.policy_document].append(other.policy_document)
                relationships[other.policy_document].append(row.policy_document)
    return relationships
