"""Source-supported diagnostic normalization with original-character spans.

No authoritative wording is changed. The comparison/footnote rules intentionally
match the native-word audit; parity tests prevent divergent normalization.
This module imports neither audit nor reading_order, avoiding a dependency cycle.
"""

import re

VERSION = "source-text-alignment-v1"

_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})

_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")

_LIGATURE_SPLIT = re.compile(r"(\w*[ﬀﬁﬂﬃﬄﬅﬆ]\w*)\s+(\w+)")

def footnote_markers(regions):
    body = [r for r in regions if r.get("kind") == "native_line" and r.get("font_size")
        and r.get("role") not in {"header", "footer"} and len(r.get("text", "")) > 20]
    sizes = sorted(r["font_size"] for r in body)
    size = sizes[len(sizes)//2] if sizes else None
    markers = set()
    for r in body:
        # Joined superscripts are normalized only when a smaller source footnote
        # supplies the same marker. Arbitrary product codes are not split.
        if size and r["font_size"] <= size*.85:
            match = re.match(r"^\s*([1-9]\d?)\s*(?:[A-Z][a-z]|A\b)", r.get("text", "").translate(_SUPERSCRIPTS))
            if match:
                markers.add(match[1])
    return markers

def comparison_text(text, markers=(), vocabulary=()):
    # Expand only typographic glyph variants, not general compatibility Unicode.
    # Ligature-fragment joins require the resulting whole word in the other text.
    value = _LIGATURE_SPLIT.sub(lambda m: m.group(1)+m.group(2)
        if (m.group(1)+m.group(2)).translate(_LIGATURES) in vocabulary else m.group(0), text)
    value = value.translate(_LIGATURES).translate(_SUPERSCRIPTS)
    if markers:
        alternatives = "|".join(sorted(markers, key=len, reverse=True))
        value = re.sub(rf"(?<=[^\W\d_])({alternatives})(?=\W|$)", r" \1", value)
        value = re.sub(rf"(?<!\w)({alternatives})(?=[^\W\d_])", r"\1 ", value)
    return value


def _sub_with_spans(value, spans, pattern, transform):
    pieces, mapped, end = [], [], 0
    for match in re.finditer(pattern, value):
        pieces.append(value[end:match.start()])
        mapped.extend(spans[end:match.start()])
        replacement, replacement_spans = transform(match, spans)
        pieces.append(replacement)
        mapped.extend(replacement_spans)
        end = match.end()
    pieces.append(value[end:])
    mapped.extend(spans[end:])
    return "".join(pieces), mapped


def comparison_text_with_spans(text, markers=(), vocabulary=()):
    """Return normalized diagnostic text and each character's original span.

    Inserted whitespace maps to an empty span; a ligature's expanded characters
    map to its original glyph. Deleted recognition whitespace is never deleted
    from the authoritative input. Its bounds remain inside a joined word span.
    """
    spans = [(i, i+1) for i in range(len(text))]
    def join(match, current):
        if (match.group(1)+match.group(2)).translate(_LIGATURES) in vocabulary:
            return (match.group(1)+match.group(2),
                    current[match.start(1):match.end(1)]+current[match.start(2):match.end(2)])
        return match.group(0), current[match.start():match.end()]
    value, spans = _sub_with_spans(text, spans, _LIGATURE_SPLIT, join)
    expanded, expanded_spans = [], []
    for char, span in zip(value, spans):
        replacement = char.translate(_LIGATURES).translate(_SUPERSCRIPTS)
        expanded.append(replacement)
        expanded_spans.extend([span]*len(replacement))
    value, spans = "".join(expanded), expanded_spans
    if markers:
        alternatives = "|".join(sorted(markers, key=len, reverse=True))
        def before(match, current):
            start = current[match.start()][0]
            return " " + match.group(0), [(start, start)]+current[match.start():match.end()]
        value, spans = _sub_with_spans(value, spans, rf"(?<=[^\W\d_])({alternatives})(?=\W|$)", before)
        def after(match, current):
            end = current[match.end()-1][1]
            return match.group(0) + " ", current[match.start():match.end()]+[(end, end)]
        value, spans = _sub_with_spans(value, spans, rf"(?<!\w)({alternatives})(?=[^\W\d_])", after)
    assert len(value) == len(spans)
    return value, spans


def lex_with_source_spans(text, markers=(), vocabulary=()):
    value, spans = comparison_text_with_spans(text, markers, vocabulary)
    return [(match.group(0), spans[match.start()][0], spans[match.end()-1][1])
            for match in re.finditer(r"\w+|[^\w\s]", value, flags=re.UNICODE)]
