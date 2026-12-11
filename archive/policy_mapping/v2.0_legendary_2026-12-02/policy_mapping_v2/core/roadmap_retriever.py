"""Deterministic lexical retrieval of full Roadmap criteria."""

from __future__ import annotations

import math
import re
from collections import Counter

from policy_mapping_v2.core.config import ROADMAP_RETRIEVAL_CANDIDATES
from policy_mapping_v2.core.knowledge_loader import load_roadmap_actions

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def _stem(token: str) -> str:
    """Return a conservative English retrieval stem.

    The Roadmap criteria use nouns such as ``restoration`` while extracted
    atomic measures commonly use verbs such as ``restore``.  Normalizing both
    to one retrieval form prevents grammatical inflection (including singular
    versus plural) from outweighing the substantive match.
    """

    suffixes = (
        ("ations", 6),
        ("ation", 5),
        ("ments", 5),
        ("ment", 4),
        ("ing", 3),
        ("ied", 3),
        ("ies", 3),
        ("ed", 2),
        ("es", 2),
        ("s", 1),
        ("e", 1),
    )
    for suffix, width in suffixes:
        if token.endswith(suffix) and len(token) - width >= 4:
            return token[:-width]
    return token


def _tokens(text: str) -> list[str]:
    return [
        _stem(token.casefold())
        for token in _TOKEN_RE.findall(text)
        if len(token) > 2
    ]


def _search_text(row: dict) -> str:
    fields = [
        row.get("roadmap_action_in_brief", ""),
        row.get("full_description", ""),
        " ".join(row.get("required_object", []) or []),
        " ".join(row.get("interventions", []) or []),
        " ".join(row.get("required_outcomes", []) or []),
        " ".join(row.get("mandatory_qualifiers", []) or []),
        " ".join(row.get("disqualifiers", []) or []),
    ]
    return " ".join(str(value) for value in fields)


_ROWS = load_roadmap_actions()
_ROW_TOKENS = [Counter(_tokens(_search_text(row))) for row in _ROWS]
_DF = Counter()
for token_counts in _ROW_TOKENS:
    _DF.update(token_counts.keys())


def retrieve_roadmap_options(*, candidate_text: str, candidate_domain: str,
                             preferred_action_numbers=()) -> list[dict]:
    query = Counter(_tokens(candidate_text))
    scored: list[tuple[float, dict]] = []
    n = max(len(_ROWS), 1)
    for row, counts in zip(_ROWS, _ROW_TOKENS):
        score = 0.0
        for token, query_count in query.items():
            if token not in counts:
                continue
            idf = math.log((n + 1) / (_DF[token] + 1)) + 1.0
            score += min(query_count, counts[token]) * idf
        if row.get("domain") == candidate_domain:
            score += 8.0
        title = str(row.get("roadmap_action_in_brief", "")).casefold()
        if "other" in title:
            score -= 1.0
        scored.append((score, row))
    scored.sort(key=lambda item: (
        item[1]["roadmap_action_number"] not in preferred_action_numbers,
        -item[0], str(item[1]["roadmap_action_number"])))
    return [row for _, row in scored[:ROADMAP_RETRIEVAL_CANDIDATES]]
