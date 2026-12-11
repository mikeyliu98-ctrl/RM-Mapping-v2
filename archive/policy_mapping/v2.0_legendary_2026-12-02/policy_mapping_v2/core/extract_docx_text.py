"""Extract DOCX body content in source order for auditable prompt generation.

Paragraphs and tables are emitted where they occur in the document body.  This
keeps rule definitions, examples, and decision tables in their authoritative
order instead of moving all tables to the end of the extracted text.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph


def iter_body_blocks(document: DocxDocument):
    """Yield body paragraphs and tables in their original order."""

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, document)
        elif tag == "tbl":
            yield Table(child, document)


def extract_text(source: Path) -> str:
    """Return stable plain text while retaining heading and table structure."""

    document = Document(source)
    lines: list[str] = []
    for block in iter_body_blocks(document):
        if isinstance(block, Paragraph):
            text = " ".join(block.text.split())
            if not text:
                continue
            style_name = (block.style.name if block.style else "").strip().lower()
            if style_name.startswith("heading"):
                level = style_name.removeprefix("heading").strip() or "1"
                marker = "#" * max(1, min(int(level), 6)) if level.isdigit() else "#"
                lines.append(f"{marker} {text}")
            else:
                lines.append(text)
            continue

        lines.append("[TABLE]")
        for row in block.rows:
            values = [" ".join(cell.text.split()) for cell in row.cells]
            if any(values):
                lines.append(" | ".join(values))
        lines.append("[/TABLE]")
    return "\n".join(lines).strip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, nargs="?")
    args = parser.parse_args()

    content = extract_text(args.source)
    if args.destination is None:
        print(content, end="")
        return
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    args.destination.write_text(content, encoding="utf-8")
    print(f"Wrote {len(content):,} characters to {args.destination}")


if __name__ == "__main__":
    main()
