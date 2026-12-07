"""Project original Word main-story paragraphs and flat tables with physical coordinates."""

from __future__ import annotations

import io
import re
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml import etree

from fli.docx_outline import DocxOutline
from fli.source_fidelity import main_paragraphs, original_blocks
from fli_demo.native_source_excel import divider, table, valid_headers


def check_parts(source):
    with ZipFile(io.BytesIO(source)) as package:
        for name in package.namelist():
            if name.startswith(("word/header", "word/footer", "word/comments", "word/embeddings/", "word/media/")):
                raise ValueError(f"Unsupported Word story or object: {name}")
            if name in {"word/footnotes.xml", "word/endnotes.xml"}:
                root = etree.fromstring(package.read(name))
                if any(n.get(qn("w:type")) not in {"separator", "continuationSeparator"} for n in root):
                    raise ValueError(f"Unsupported Word note content: {name}")
        body = etree.fromstring(package.read("word/document.xml"))
        for name in ("hyperlink", "drawing", "pict", "del", "ins", "moveFrom", "moveTo", "altChunk"):
            if next(body.iter(qn("w:" + name)), None) is not None:
                raise ValueError(f"Unsupported Word relationship or object: {name}")


def word_snapshot(source):
    check_parts(source)
    blocks, tables = original_blocks(source)
    document = Document(io.BytesIO(source))
    outline = DocxOutline(document)
    paragraphs = {i: Paragraph(p, document) for i, p in enumerate(main_paragraphs(document), 1)}
    lines, mapping = [], []
    seen = set()

    def check_paragraph(p):
        if (
            p.get("inlineObjects")
            or p.get("fields")
            or (p.get("numbering") or {}).get("status") not in {None, "suppressed"}
        ):
            raise ValueError(f"Unsupported fields, list markers or inline objects in paragraph {p['ordinal']}")

    def spacer():
        if lines and lines[-1]:
            lines.append("")

    for block in blocks:
        coordinate = block["coordinate"]
        if coordinate["kind"] == "paragraph":
            p = block["paragraphs"][0]
            check_paragraph(p)
            ordinal = p["ordinal"]
            paragraph = paragraphs[ordinal]
            authored = outline.authored(paragraph)
            level = authored["level"] if authored is not None else outline.level(paragraph)
            if authored is None and paragraph.style is not None and paragraph.style.name == "Title":
                level = 1
            if level and level > 6:
                raise ValueError(f"Word outline depth above Markdown's six levels at paragraph {ordinal}")
            spacer()
            for i, content in enumerate(p["text"].split("\n"), 1):
                if re.search(r"[\r\v\f\x1c-\x1e\x85\u2028\u2029]", content):
                    raise ValueError(f"Unsupported page or carriage break at paragraph {ordinal}")
                if level and i == 1:
                    content = "#" * level + " " + content
                elif re.match(r"^\s*(?:#{1,6}(?:\s|$)|\|)", content):
                    content = "\\" + content
                lines.append(content)
                mapping.append(
                    {"line": len(lines), "kind": "paragraph", "paragraph": ordinal, "part": i, "outlineLevel": level}
                )
            continue
        ident = coordinate["table"]
        if ident in seen:
            continue
        seen.add(ident)
        info = tables[ident]
        width = info["columnCount"]
        cells = info["cells"]
        if width < 2 or info["rowCount"] < 2 or any(c["rowSpan"] != 1 or c["columnSpan"] != 1 for c in cells):
            raise ValueError(f"Word table {ident + 1} is not a flat grid with a header and data")
        if not all(c["headerRow"] for c in cells[:width]):
            # Many unmarked Word tables have a column of amounts or ISO dates below its textual label.
            # A table of names/descriptions alone needs an explicit repeat-on-page header.
            first = ["\n".join(p["text"] for p in c["paragraphs"]) for c in cells[:width]]
            typed = re.compile(r"(?:[$€£]?[-+]?\d[\d,.]*%?|\d{4}-\d{2}-\d{2})")
            distinctive = any(
                not typed.fullmatch(first[col].strip())
                and all(
                    typed.fullmatch("\n".join(p["text"] for p in c["paragraphs"]).strip())
                    for c in cells[width + col :: width]
                )
                for col in range(width)
            )
            if not distinctive or not valid_headers(first):
                raise ValueError(f"Ambiguous first row on unmarked Word table {ident + 1}")
        spacer()
        for r in range(info["rowCount"]):
            receipt_cells, values = [], []
            for col, cell in enumerate(cells[r * width : (r + 1) * width], 1):
                for p in cell["paragraphs"]:
                    check_paragraph(p)
                parts = cell["paragraphs"]
                # A line break and an inter-paragraph break share the text projection;
                # original paragraph ordinals and lengths retain their distinction.
                values.append("\n".join(p["text"] for p in parts))
                receipt_cells.append(
                    {
                        "column": col,
                        "paragraphs": [p["ordinal"] for p in parts],
                        "lengths": [len(p["text"]) for p in parts],
                    }
                )
            if not r and not valid_headers(values):
                raise ValueError(f"Word table {ident + 1} has ambiguous or blank column labels")
            repeats = cells[r * width]["headerRow"]
            # tblHeader specifies repeated page rows, not the semantic type of each row.
            # Extra repeating rows can be unambiguously numeric data (as in the GSA schedule).
            if r and repeats and not all(re.fullmatch(r"[$€£]?[-+]?\d[\d,.]*%?", v.strip()) for v in values):
                raise ValueError(f"Ambiguous repeating header or data at Word table {ident + 1} row {r + 1}")
            lines.append(table(values))
            mapping.append(
                {
                    "line": len(lines),
                    "kind": "tableRow",
                    "repeatsAsHeader": repeats,
                    "table": ident + 1,
                    "row": r + 1,
                    "role": "header" if not r else "data",
                    "cells": receipt_cells,
                }
            )
            if not r:
                lines.append(divider(width))
    return lines, {"kind": "word", "lines": mapping}
