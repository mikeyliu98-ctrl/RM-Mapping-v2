"""Source-backed diagnostic equivalence for discretionary line-end hyphens."""

from collections import Counter
import re

VERSION = "source-line-hyphen-equivalence-v1"
LETTERS = r"[^\W\d_]+"
BREAK = re.compile(rf"(?<!\w)({LETTERS})([-\u00ad\u2010])[ \t]*\r?\n[ \t]*({LETTERS})(?!\w)")


def _source_pair(left, mark, right, regions):
    first = [r for r in regions if r.get("kind") == "native_line" and
        r.get("text", "").rstrip().endswith(left + mark)]
    second = [r for r in regions if r.get("kind") == "native_line" and
        re.match(re.escape(right) + r"(?!\w)", r.get("text", "").lstrip())]
    for a in first:
        for b in second:
            aa, bb = a.get("bbox"), b.get("bbox")
            if not aa or not bb or a.get("role") != b.get("role"):
                continue
            if any(a.get(key) is not None and b.get(key) is not None and a[key] != b[key]
                   for key in ("column", "band")):
                continue
            height = max(aa["y1"]-aa["y0"], bb["y1"]-bb["y0"])
            if (0 < bb["y0"]-aa["y0"] <= 2.2*height and abs(aa["x0"]-bb["x0"]) <= max(12, height)
                    and min(aa["x1"], bb["x1"]) > max(aa["x0"], bb["x0"])):
                return [a["region_id"], b["region_id"]]
    return None


def match_line_hyphens(expected, actual, native_text, regions):
    """Spend only unmatched output words; preserve each repeated occurrence.

    No source/output text is edited. A match cannot excuse a missing fragment,
    number, or code by dropping it: both source fragments must currently be
    missing, and one unused exact whole-word occurrence must exist in output.
    """
    expected = Counter(expected)
    available = actual - expected
    changes = []
    for match in BREAK.finditer(native_text):
        left, mark, right = match.groups()
        whole = left + right
        if not right[0].islower() or len(whole) < 4 or available[whole] < 1:
            continue
        needed = Counter((left, right))
        if needed - (expected - actual):
            continue
        source_ids = _source_pair(left, mark, right, regions)
        if not source_ids:
            continue
        expected.subtract(needed)
        expected[whole] += 1
        available[whole] -= 1
        changes.append({"kind": "source_line_end_hyphen", "source_region_ids": source_ids,
            "source_fragments": [left, right], "matched_output_word": whole,
            "native_character_range": [match.start(), match.end()]})
    return +expected, changes


def match_scoped_hyphens(expected, actual, regions, tables):
    """Match adjacent measured lines even when PDF serialization interleaves cells.

    Spend unmatched occurrences once. Both fragments must be missing and the whole
    word must exist. Same-cell geometry and a unique next line prevent joining text
    from neighboring columns. Numbers, source wording and output remain unchanged.
    """
    expected = Counter(expected)
    available = actual - expected
    changes = []
    lines = [r for r in regions if r.get("kind") == "native_line" and r.get("bbox")]
    boxes = [b for t in tables for b in t.get("cell_boxes", []) if b]
    def scopes(line):
        b = line["bbox"]; x, y = (b["x0"]+b["x1"])/2, (b["y0"]+b["y1"])/2
        return {i for i, box in enumerate(boxes) if box["x0"] <= x <= box["x1"] and box["y0"] <= y <= box["y1"]}
    for first in lines:
        end = re.search(rf"({LETTERS})([-\u00ad\u2010])\s*$", first.get("text", ""))
        if not end:
            continue
        left, mark = end.groups()
        options = []
        for second in lines:
            start = re.match(rf"\s*({LETTERS})(?!\w)", second.get("text", ""))
            if not start or not start[1][0].islower():
                continue
            if not scopes(first).intersection(scopes(second)):
                continue
            right = start[1]
            if _source_pair(left, mark, right, [first, second]):
                options.append((second, right))
        if len(options) != 1:
            continue
        second, right = options[0]; whole = left + right
        needed = Counter((left, right))
        if len(whole) < 4 or available[whole] < 1 or needed - (expected-actual):
            continue
        expected.subtract(needed); expected[whole] += 1; available[whole] -= 1
        changes.append({"kind": "measured_same_cell_line_hyphen", "source_region_ids": [first["region_id"], second["region_id"]],
            "source_fragments": [left, right], "matched_output_word": whole})
    return +expected, changes
