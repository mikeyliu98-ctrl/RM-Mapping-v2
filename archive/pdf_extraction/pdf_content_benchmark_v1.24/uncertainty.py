"""Classify narrow structural annotations without changing saved extraction notes."""
import re

VERSION = "continuation-notes-v1"

# Full-string grammars are intentional: a continuation can also contain missing or
# unreadable source content, and such mixed/unknown notes must still block acceptance.
_NOUN = r"(?:paragraph|(?:list )?item|(?:body )?sentence)"
_PREFIX = rf"(?:the |this )(?:final |visible |final visible |discussion )?{_NOUN}"
_BOUNDARY = r"(?:bottom(?: edge)? of (?:the |this |the supplied )page|bottom edge of the supplied page)"
_QUOTE = r"[“\"][^“”\"\n]+[”\"]"
_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"This paragraph continues in the next body-text block after the (?:(?:orange|blue|green|red|yellow|gray|grey|colored) )?(?:callout|pull-quote|pull quote)\.",
    r"Continuation of the preceding paragraph\.",
    rf"{_PREFIX} continues beyond the {_BOUNDARY}\.",
    rf"{_PREFIX} continues beyond the {_BOUNDARY}; (?:its continuation is not visible|only the visible text is transcribed)\.",
    rf"{_PREFIX} continues beyond the {_BOUNDARY}; only the visible wording through {_QUOTE} is transcribed\.",
    rf"{_PREFIX} continues beyond the {_BOUNDARY}; the visible text ends with {_QUOTE}\.",
    rf"{_PREFIX} continues beyond the {_BOUNDARY}; only the visible text ending in {_QUOTE} is transcribed\.",
    rf"{_PREFIX} ends at {_QUOTE} at the bottom of the page; its continuation is not present on this page\.",
    rf"The (?:paragraph|sentence|list item) continues (?:on|onto) the (?:next|following) page\.",
    rf"The (?:paragraph|sentence|list item) continues from the (?:previous|preceding) page\.",
))
_RISK = re.compile(r"\b(?:unreadable|illegible|uncertain|missing|omitted|omission|incomplete|untranscribed|cropped|cannot|unsure)\b|not transcribed|could not", re.IGNORECASE)


def classify_notes(notes):
    """Return original notes in substantive/clearly benign groups; never mutate."""
    structural, substantive = [], []
    for note in notes or []:
        text = " ".join(note.split()) if isinstance(note, str) else ""
        benign = bool(text) and not _RISK.search(text) and any(p.fullmatch(text) for p in _PATTERNS)
        (structural if benign else substantive).append(note)
    return {"continuation_annotations": structural, "substantive_uncertainty_notes": substantive}


def substantive_uncertainty_notes(notes):
    return classify_notes(notes)["substantive_uncertainty_notes"]


def page_uncertainty(page):
    """Scoped diagnostic/provenance annotations; no new extraction-schema fields."""
    result = {"version": VERSION, "continuation_annotations": [], "substantive_uncertainty_notes": []}

    def add(notes, scope, block_id=None, cell=None):
        for kind, values in classify_notes(notes).items():
            result[kind].extend({"scope": scope, "block_id": block_id, "cell": cell, "note": note} for note in values)

    add(page.get("uncertainty_notes"), "page")
    for block in page.get("blocks", []):
        add(block.get("uncertainty_notes"), "block", block.get("block_id"))
        table = block.get("table")
        if table:
            add(table.get("uncertainty_notes"), "table", block.get("block_id"))
            for cell in table.get("cells", []):
                add(cell.get("uncertainty_notes"), "cell", block.get("block_id"),
                    {"row": cell.get("row"), "column": cell.get("column")})
    return result
