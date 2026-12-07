"""Opt-in DOCX source blocks, independently of the provider's passage vectors.

Only validated original/main-body mappings are called source structure. Unsupported
constructs fail closed. Provider headers/footers remain separately labelled evidence.
No layout, numbering label or semantic qualifier relationship is inferred.
"""

from __future__ import annotations

import hashlib
import html
import io
import re
import unicodedata

from docx import Document
from docx.oxml.ns import nsmap, qn
from docx.text.paragraph import Paragraph
from lxml import etree

from fli.checkpoints import digest

PROFILE = "microsoft-indexer-source-fidelity-v1"
SCHEMA = "fli.docx-source-blocks.v1"
EXTERNAL_ROLES = {"pageHeader": "PageHeader", "pageFooter": "PageFooter", "pageNumber": "PageNumber"}
LIMITATIONS = [
    "Original structure covers DOCX main-body paragraphs and tables only, not complete original-document structure.",
    "Headers/footers/page numbers are separately labelled provider-only evidence without original-region mapping.",
    "Numbering definitions are preserved; printed ordinal markers and semantic qualifier scope are not inferred.",
    "Drawing text boxes retain anchored Word text in XML order. Visual layout and symbol-font glyphs are unresolved.",
    "Footnotes, endnotes, revisions and nested tables are unsupported.",
    "Fields retain their cached visible text and field properties; no field evaluation is performed.",
    "Existing passage vectors and locations are unchanged; expand search through outline section selectors.",
]


def require(condition, message):
    if not condition:
        raise ValueError("source fidelity: " + message)


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def local(tag):
    return tag.rsplit("}", 1)[-1]


def xml_value(node):
    """Lossless attribute/child model for numbering; no XML strings in evidence."""
    return {
        "name": local(node.tag),
        "qualifiedName": node.tag,
        "attributes": {local(k): v for k, v in node.attrib.items()},
        "qualifiedAttributes": dict(node.attrib),
        "text": node.text,
        "tail": node.tail,
        "children": [xml_value(child) for child in node],
    }


def numbering(paragraph, document):
    properties, origins = {}, {}
    levels = [("paragraph", paragraph._p.pPr)]
    style, seen = paragraph.style, set()
    while style is not None:
        require(style.style_id not in seen, "cyclic paragraph style ancestry")
        seen.add(style.style_id)
        levels.append(("style:" + style.style_id, style.element.pPr))
        style = style.base_style
    for origin, props in levels:
        num = None if props is None else props.numPr
        if num is not None:
            for key in ("numId", "ilvl") if origin == "paragraph" else ("numId",):
                value = getattr(num, key)
                if key not in properties and value is not None:
                    properties[key], origins[key] = int(value.val), origin
    if not properties or properties.get("numId") == 0:
        return None if not properties else {"properties": properties, "origins": origins, "status": "suppressed"}
    require("numId" in properties, "list level has no effective numbering identity")
    root = document.part.numbering_part.element
    instances = [n for n in root if n.tag == qn("w:num") and n.get(qn("w:numId")) == str(properties["numId"])]
    require(len(instances) == 1, "numbering instance missing or ambiguous")
    instance = instances[0]
    ids = instance.findall(qn("w:abstractNumId"))
    require(len(ids) == 1, "abstract numbering identity unavailable")
    abstract_id = ids[0].get(qn("w:val"))
    abstracts = [n for n in root if n.tag == qn("w:abstractNum") and n.get(qn("w:abstractNumId")) == abstract_id]
    require(len(abstracts) == 1, "abstract numbering definition missing or ambiguous")
    if "ilvl" not in properties:
        # ISO/IEC 29500 links the applied paragraph style to an abstract level
        # by pStyle. An ancestor can supply numId but have its own, different link.
        by_style = {}
        for level in abstracts[0].findall(qn("w:lvl")):
            link = level.find(qn("w:pStyle"))
            if link is not None and (style_id := link.get(qn("w:val"))) in seen:
                require(style_id not in by_style, "ambiguous style-linked numbering level")
                by_style[style_id] = level
        applied = paragraph._p.style
        require(applied in by_style or len(by_style) <= 1, "ambiguous style-linked numbering level")
        if by_style:
            selected = by_style[applied] if applied in by_style else next(iter(by_style.values()))
            properties["ilvl"] = int(selected.get(qn("w:ilvl")))
            origins["ilvl"] = "abstract-pStyle"
        elif origins["numId"] == "paragraph":
            properties["ilvl"], origins["ilvl"] = 0, "word-default"
        else:
            # Effective level is not established; retain explicit unknown status.
            properties["ilvl"], origins["ilvl"] = None, "unresolved-style-level"
    require(properties["ilvl"] is None or 0 <= properties["ilvl"] <= 8, "invalid numbering level")
    return {
        "properties": properties,
        "origins": origins,
        "status": "unresolved_preserved_properties",
        "abstract": etree.tostring(abstracts[0], encoding="unicode", with_tail=False),
        "instance": etree.tostring(instance, encoding="unicode", with_tail=False),
    }


MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
SHAPE_NS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
GROUP_NS = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
DRAWING_CHOICE_NAMESPACES = {nsmap["w"], SHAPE_NS, GROUP_NS}
BOX_PARENTS = {"{" + SHAPE_NS + "}txbx", "{urn:schemas-microsoft-com:vml}textbox"}
UNSUPPORTED = {
    qn("w:" + name)
    for name in ("del", "ins", "moveFrom", "moveTo", "footnoteReference", "endnoteReference", "altChunk")
}


def prepare_word_drawings(document):
    """Resolve run-level drawing alternatives before traversing Word paragraphs."""
    selected_branches, discarded = [], set()
    for alternate in document.element.body.iter(MC + "AlternateContent"):
        if any(ancestor in discarded or ancestor.tag == qn("w:rPr") for ancestor in alternate.iterancestors()):
            continue  # Run formatting and discarded branches do not contribute displayed source.
        parent = alternate.getparent()
        require(parent.tag == qn("w:r"), "unsupported alternate content outside a run")
        choices = alternate.findall(MC + "Choice")
        fallbacks = alternate.findall(MC + "Fallback")
        require(
            choices and len(fallbacks) <= 1 and list(alternate) == choices + fallbacks, "malformed alternate content"
        )
        selected = None
        for choice in choices:
            needs = choice.get("Requires", "").split()
            require(needs and all(prefix in choice.nsmap for prefix in needs), "invalid alternate requirements")
            if selected is None and all(choice.nsmap[prefix] in DRAWING_CHOICE_NAMESPACES for prefix in needs):
                selected = choice
        if selected is None:
            require(fallbacks, "no supported alternate representation")
            selected = fallbacks[0]
        require(
            len(selected) and all(ch.tag in {qn("w:drawing"), qn("w:pict")} for ch in selected),
            "unsupported alternate run content",
        )
        discarded.update(branch for branch in alternate if branch is not selected)
        selected_branches.append((alternate, selected))
    # Requires contains lexical prefixes. Resolve every nested choice in its
    # original namespace scope before moving its enclosing drawing.
    for alternate, selected in reversed(selected_branches):
        for child in list(selected):
            alternate.addprevious(child)
        alternate.getparent().remove(alternate)


def main_paragraphs(document):
    # Embedded box paragraphs are addressed within their host. Duplicate
    # fallback branches and box interiors never consume main-story coordinates.
    return (p for p in document.element.body.iter(qn("w:p")) if next(p.iterancestors(qn("w:p")), None) is None)


def box_text(paragraphs):
    return "\n" + "\n".join(p["text"] for p in paragraphs) + "\n"


def inline_objects(paragraph):
    objects = paragraph.get("inlineObjects", [])
    require(isinstance(objects, list) and all(isinstance(obj, dict) for obj in objects), "invalid inline object list")
    return objects


def box_paragraphs(obj):
    children = obj.get("paragraphs")
    require(
        isinstance(children, list)
        and children
        and all(isinstance(p, dict) for p in children)
        and all(type(p.get("ordinal")) is int and p["ordinal"] == i for i, p in enumerate(children, 1)),
        "invalid text box paragraphs",
    )
    return children


def paragraphs_with_boxes(paragraphs):
    for paragraph in paragraphs:
        yield paragraph
        for obj in inline_objects(paragraph):
            if obj.get("kind") == "textBox":
                for child in box_paragraphs(obj):
                    require(
                        all(o.get("kind") == "symbol" for o in inline_objects(child)), "nested text box unsupported"
                    )
                    yield child


def paragraph_data(element, document, ordinal):
    require(not any(x.tag in UNSUPPORTED for x in element.iter()), "unsupported paragraph construct")
    boxes = list(element.iter(qn("w:txbxContent")))
    require(
        all(
            box.getparent().tag in BOX_PARENTS and next(box.iterancestors(qn("w:txbxContent")), None) is None
            for box in boxes
        ),
        "unsupported paragraph construct: text box",
    )
    runs, fields, field_stack, objects = [], [], [], []
    offset = 0
    consumed_boxes = []
    for run in element.iter(qn("w:r")):
        if next(run.iterancestors(qn("w:p")), None) is not element:
            continue
        pieces = io.StringIO()
        for node in run:
            kind = local(node.tag)
            require(node.tag == qn("w:" + kind), "unsupported run namespace")
            if kind == "t":
                pieces.write(node.text or "")
            elif kind == "tab":
                pieces.write("\t")
            elif kind == "br" and node.get(qn("w:type")) == "page":
                # Form feed cannot occur in literal Word XML text. Keep the break
                # in its original run, distinct from an ordinary line break.
                pieces.write("\f")
            elif kind in {"br", "cr"}:
                require(node.get(qn("w:type"), "textWrapping") == "textWrapping", "non-text run break")
                pieces.write("\n")
            elif kind == "noBreakHyphen":
                pieces.write("\u2011")
            elif kind == "softHyphen":
                pieces.write("\u00ad")
            elif kind == "sym":
                font, code = node.get(qn("w:font")), node.get(qn("w:char"))
                require(font and code and re.fullmatch(r"[0-9a-fA-F]{4}", code), "invalid font symbol")
                objects.append({"kind": "symbol", "offset": offset + pieces.tell(), "font": font, "char": code})
                pieces.write("\ufffc")  # Text projection of an object with a font-dependent glyph.
            elif kind in {"drawing", "pict"}:
                for box in node.iter(qn("w:txbxContent")):
                    children = list(body_children(box))
                    require(children and all(p.tag == qn("w:p") for p in children), "unsupported text box contents")
                    paragraphs = [paragraph_data(p, document, i) for i, p in enumerate(children, 1)]
                    objects.append({"kind": "textBox", "offset": offset + pieces.tell(), "paragraphs": paragraphs})
                    pieces.write(box_text(paragraphs))
                    consumed_boxes.append(box)
            elif kind == "fldChar":
                field_kind = node.get(qn("w:fldCharType"))
                fields.append(xml_value(node))
                if field_kind == "begin":
                    field_stack.append(False)
                elif field_kind == "separate":
                    require(field_stack and not field_stack[-1], "malformed cached field boundary")
                    field_stack[-1] = True
                elif field_kind == "end":
                    require(field_stack, "unbalanced cached field")
                    field_stack.pop()
                else:
                    require(False, "unsupported field boundary")
            elif kind == "instrText":
                require(field_stack and not field_stack[-1], "unbound field instruction")
                fields.append(xml_value(node))
            elif kind not in {"rPr", "lastRenderedPageBreak"}:
                require(False, "unsupported run element")
        runs.append(pieces.getvalue())
        offset += len(runs[-1])
    require(boxes == consumed_boxes, "unbound text box")
    require(not field_stack, "field crosses paragraph boundary")
    fields.extend(
        xml_value(node)
        for node in element.iter(qn("w:fldSimple"))
        if next(node.iterancestors(qn("w:p")), None) is element
    )
    return {
        "ordinal": ordinal,
        "text": "".join(runs),
        "runs": runs,
        **({"inlineObjects": objects} if objects else {}),
        "numbering": numbering(Paragraph(element, document), document),
        **({"fields": fields, "fieldStatus": "cached-display-only"} if fields else {}),
    }


def content_children(element, kinds, properties):
    """Unwrap content controls without descending past a body, table, row or cell boundary."""
    for child in element:
        if child.tag == qn("w:sdt"):
            contents = child.findall(qn("w:sdtContent"))
            require(len(contents) == 1, "content control has no unique content")
            yield from content_children(contents[0], kinds, properties)
        elif child.tag in kinds:
            yield child
        else:
            require(
                child.tag in properties or child.tag in {qn("w:bookmarkStart"), qn("w:bookmarkEnd"), qn("w:proofErr")},
                "unsupported body/cell structure",
            )


def body_children(element):
    return content_children(element, {qn("w:p"), qn("w:tbl")}, {qn("w:sectPr"), qn("w:tcPr")})


def original_blocks(source):
    document = Document(io.BytesIO(source))
    prepare_word_drawings(document)
    defaults = document.styles.element.find(qn("w:docDefaults"))
    require(defaults is None or not list(defaults.iter(qn("w:numPr"))), "default-style numbering unsupported")
    require(
        not any(
            s.get(qn("w:type")) == "table" and list(s.iter(qn("w:numPr")))
            for s in document.styles.element.findall(qn("w:style"))
        ),
        "table-style numbering unsupported",
    )
    require(not document.element.body.findall(".//" + qn("w:tbl") + "/.//" + qn("w:tbl")), "nested tables unsupported")
    ordinals = {p: i for i, p in enumerate(main_paragraphs(document), 1)}
    blocks, tables = [], []
    for child in body_children(document.element.body):
        if child.tag == qn("w:p"):
            blocks.append(
                {
                    "coordinate": {"kind": "paragraph", "paragraph": ordinals[child]},
                    "paragraphs": [paragraph_data(child, document, ordinals[child])],
                }
            )
            continue
        table_id = len(tables)
        rows = list(content_children(child, {qn("w:tr")}, {qn("w:tblPr"), qn("w:tblGrid")}))
        grid = child.find(qn("w:tblGrid"))
        require(grid is not None and len(grid) > 0, "table grid unavailable")
        width, cells, active = len(grid), [], {}
        for r, row in enumerate(rows):
            props = row.find(qn("w:trPr"))
            if props is not None:
                require(
                    all(props.find(qn("w:" + n)) is None for n in ("gridBefore", "gridAfter")),
                    "omitted table grid cells unsupported",
                )
            header_prop = props.find(qn("w:tblHeader")) if props is not None else None
            require(
                header_prop is None or header_prop.get(qn("w:val"), "1") in {"0", "1", "false", "true", "off", "on"},
                "invalid header-row boolean",
            )
            header = header_prop is not None and header_prop.get(qn("w:val"), "1") not in {"0", "false", "off"}
            column, next_active = 0, {}
            for tc in content_children(row, {qn("w:tc")}, {qn("w:trPr"), qn("w:tblPrEx")}):
                pr = tc.find(qn("w:tcPr"))
                span = pr.find(qn("w:gridSpan")) if pr is not None else None
                count = int(span.get(qn("w:val"))) if span is not None else 1
                require(count > 0 and column + count <= width, "table cell crosses grid")
                merge = pr.find(qn("w:vMerge")) if pr is not None else None
                paragraphs = list(body_children(tc))
                require(all(p.tag == qn("w:p") for p in paragraphs), "nested table unsupported")
                ps = [paragraph_data(p, document, ordinals[p]) for p in paragraphs]
                if merge is not None and merge.get(qn("w:val"), "continue") == "continue":
                    anchors = [active.get(c) for c in range(column, column + count)]
                    require(
                        anchors and anchors[0] is not None and all(a is anchors[0] for a in anchors),
                        "vertical merge has no unique anchor",
                    )
                    anchor = anchors[0]
                    require(
                        anchor["columnSpan"] == count and not any(p["text"] for p in ps),
                        "vertical continuation contains source text or mismatched width",
                    )
                    anchor["rowSpan"] += 1
                    anchor.setdefault("continuations", []).append({"row": r, "paragraphs": ps})
                    for c in range(column, column + count):
                        next_active[c] = anchor
                else:
                    require(merge is None or merge.get(qn("w:val")) == "restart", "invalid vertical merge")
                    cell = {
                        "row": r,
                        "column": column,
                        "rowSpan": 1,
                        "columnSpan": count,
                        "headerRow": header,
                        "paragraphs": ps,
                    }
                    cells.append(cell)
                    if merge is not None:
                        for c in range(column, column + count):
                            next_active[c] = cell
                column += count
            require(column == width, "incomplete table grid")
            active = next_active
        table = {"table": table_id, "rowCount": len(rows), "columnCount": width, "cells": cells}
        tables.append(table)
        for cell in cells:
            blocks.append(
                {
                    "coordinate": {
                        "kind": "tableCell",
                        "table": table_id,
                        **{k: cell[k] for k in ("row", "column", "rowSpan", "columnSpan", "headerRow")},
                    },
                    "paragraphs": cell["paragraphs"],
                    **({"mergeContinuations": cell["continuations"]} if cell.get("continuations") else {}),
                }
            )
    require(blocks and any(p["text"].strip() for b in blocks for p in b["paragraphs"]), "empty source body")
    return blocks, tables


class Spans:
    def __init__(self, content, units):
        require(isinstance(content, str), "provider text missing")
        require(units in {"unicodeCodePoint", "utf16CodeUnit"}, "unsupported source span units")
        self.content, self.units = content, units
        self.boundaries = {0: 0}
        offset = 0
        for i, char in enumerate(content, 1):
            offset += 2 if units == "utf16CodeUnit" and ord(char) > 0xFFFF else 1
            self.boundaries[offset] = i

    def bounds(self, item, *, empty=False):
        spans = item.get("spans")
        require(isinstance(spans, list) and len(spans) == 1, "single provider span required")
        start, length = spans[0].get("offset"), spans[0].get("length")
        require(
            type(start) is int and type(length) is int and start >= 0 and length >= (0 if empty else 1),
            "invalid provider span",
        )
        require(
            start in self.boundaries and start + length in self.boundaries, "span outside text or inside UTF16 pair"
        )
        return self.boundaries[start], self.boundaries[start + length]


def align(blocks, tables, analysis):
    spans = Spans(analysis.get("content"), analysis.get("stringIndexType"))
    require(analysis.get("contentFormat") == "markdown", "expected provider markdown")
    paragraphs = []
    for ordinal, value in enumerate(analysis.get("paragraphs", [])):
        start, end = spans.bounds(value)
        text = value.get("content")
        require(isinstance(text, str), "paragraph text unavailable")
        addressed = spans.content[start:end]
        role = value.get("role")
        wrapped = f'<!-- {EXTERNAL_ROLES[role]}="{text}" -->' if role in EXTERNAL_ROLES else None
        require(addressed == text or addressed == wrapped, "paragraph span does not address exact text")
        paragraphs.append(
            {
                "ordinal": ordinal,
                "start": start,
                "end": end,
                "text": text,
                "role": role,
                "sourceSpan": value["spans"][0],
            }
        )
    require(paragraphs == sorted(paragraphs, key=lambda p: p["start"]), "paragraphs out of source order")
    require(
        all(a["end"] <= b["start"] for a, b in zip(paragraphs, paragraphs[1:], strict=False)), "overlapping paragraphs"
    )
    provider_tables = analysis.get("tables", [])
    require(len(provider_tables) == len(tables), "table inventories differ")
    assigned, table_ranges = set(), []
    for table, provider in zip(tables, provider_tables, strict=True):
        require(
            (provider.get("rowCount"), provider.get("columnCount")) == (table["rowCount"], table["columnCount"]),
            "table dimensions differ",
        )
        tstart, tend = spans.bounds(provider)
        table_ranges.append((tstart, tend))
        by_coordinate = {}
        for cell in provider.get("cells", []):
            key = (cell.get("rowIndex"), cell.get("columnIndex"))
            require(key not in by_coordinate, "duplicate provider cell coordinate")
            by_coordinate[key] = cell
        require(len(by_coordinate) == len(table["cells"]), "cell inventories differ")
        cell_ranges = []
        for cell in table["cells"]:
            value = by_coordinate.get((cell["row"], cell["column"]))
            require(value is not None, "original cell mapping unavailable")
            require(
                (value.get("rowSpan", 1), value.get("columnSpan", 1)) == (cell["rowSpan"], cell["columnSpan"]),
                "merged-cell spans differ",
            )
            start, end = spans.bounds(value, empty=True)
            require(tstart <= start <= end <= tend, "cell outside table")
            cell_ranges.append((start, end))
            require(
                normalize(value.get("content", "")) == normalize(" ".join(p["text"] for p in cell["paragraphs"])),
                "original and provider cell text differ",
            )
            candidates = []
            for p in paragraphs:
                if p["start"] < end and p["end"] > start:
                    require(
                        start <= p["start"] < p["end"] <= end and p["role"] not in EXTERNAL_ROLES,
                        "paragraph crosses cell or has excluded role",
                    )
                    candidates.append(p)
            bind_paragraphs(cell["paragraphs"], candidates, assigned, spans.units)
            cell["providerKind"] = value.get("kind", "content")
        require(
            sorted(cell_ranges) == cell_ranges
            and all(a[1] <= b[0] for a, b in zip(cell_ranges, cell_ranges[1:], strict=False)),
            "provider cell spans overlap or reorder",
        )
    require(
        table_ranges == sorted(table_ranges)
        and all(a[1] <= b[0] for a, b in zip(table_ranges, table_ranges[1:], strict=False)),
        "provider table spans overlap or reorder",
    )
    outside = [p for p in paragraphs if p["ordinal"] not in assigned and p["role"] not in EXTERNAL_ROLES]
    native = [p for b in blocks if b["coordinate"]["kind"] == "paragraph" for p in b["paragraphs"]]
    bind_paragraphs(native, outside, assigned, spans.units)
    require(
        len(assigned) + sum(p["role"] in EXTERNAL_ROLES for p in paragraphs) == len(paragraphs),
        "unmapped provider paragraphs",
    )
    mapped = [p["provider"]["ordinal"] for b in blocks for p in b["paragraphs"] if "provider" in p]
    require(mapped == sorted(mapped), "original/provider global order differs")
    # No unannotated source words may disappear during reconstruction. Known
    # structural markup is allowed, but arbitrary tags or residual prose are not.
    residual, previous = [], 0
    for p in paragraphs:
        residual.append(spans.content[previous : p["start"]])
        previous = p["end"]
    residual.append(spans.content[previous:])
    rest = "".join(residual)
    rest = re.sub(r"</?(?:table|thead|tbody|tr|td|th)(?:\s+(?:rowspan|colspan)=\"[1-9][0-9]*\")*\s*>", "", rest)
    rest = re.sub(r"(?m)^ {0,3}#{1,6}[ \t]+", "", rest)
    require(not rest.strip(), "unannotated provider content or unsupported markup")
    return paragraphs, spans


def bind_paragraphs(native, provider, assigned, units):
    nonempty = [p for p in native if normalize(p["text"])]
    require(len(nonempty) == len(provider), "paragraph inventories differ")
    for original, match in zip(nonempty, provider, strict=True):
        require(normalize(original["text"]) == normalize(match["text"]), "paragraph mapping is not exact in order")
        require(match["ordinal"] not in assigned, "provider paragraph assigned twice")
        assigned.add(match["ordinal"])
        original["provider"] = {"ordinal": match["ordinal"], "span": match["sourceSpan"], "stringIndexType": units}
    for original in native:
        if not normalize(original["text"]):
            original["mappingStatus"] = "original_blank_paragraph"


def paragraph_body(paragraph, *, markup):
    """Project objects in authored run order; escape source before emitting markup."""
    text = paragraph["text"]

    def literal(value):
        return html.escape(value, quote=False).replace("\f", "<page-break/>") if markup else value

    parts, position = [], 0
    for obj in inline_objects(paragraph):
        start = obj.get("offset")
        require(type(start) is int and position <= start < len(text), "invalid inline object position")
        parts.append(literal(text[position:start]))
        if obj.get("kind") == "symbol":
            font, code = obj.get("font"), obj.get("char")
            require(
                isinstance(font, str) and font and isinstance(code, str) and re.fullmatch(r"[0-9a-fA-F]{4}", code),
                "invalid font symbol",
            )
            require(text[start] == "\ufffc", "symbol position differs")
            parts.append(
                f'<symbol font="{html.escape(font, quote=True)}" char="{code}"/>'
                if markup
                else f"[Word symbol {font} 0x{code}]"
            )
            position = start + 1
        else:
            require(obj.get("kind") == "textBox", "unknown inline object")
            children = box_paragraphs(obj)
            original = box_text(children)
            require(text.startswith(original, start), "text box content differs")
            if markup:
                parts.append("<text-box>" + "\n".join(render_paragraph(p) for p in children) + "</text-box>")
            else:
                parts.append("\n" + "\n".join(paragraph_body(p, markup=False) for p in children) + "\n")
            position = start + len(original)
    parts.append(literal(text[position:]))
    return "".join(parts)


def render_paragraph(paragraph):
    num = paragraph["numbering"]
    text = paragraph_body(paragraph, markup=True)
    if num and num["status"] != "suppressed":
        props = num["properties"]
        return f'<list-item numId="{props["numId"]}" level="{props["ilvl"]}" marker="unresolved">{text}</list-item>'
    return "<p>" + text + "</p>"


def render(block):
    body = "\n".join(render_paragraph(p) for p in block["paragraphs"])
    location = block["coordinate"]
    if location["kind"] == "tableCell":
        body = (
            f'<table-cell table="{location["table"]}" row="{location["row"]}" column="{location["column"]}" '
            f'rowSpan="{location["rowSpan"]}" columnSpan="{location["columnSpan"]}">\n{body}\n</table-cell>'
        )
    return body


def block_location(block):
    ordinals = [p["ordinal"] for p in block["paragraphs"]]
    ordinals += [p["ordinal"] for c in block.get("mergeContinuations", []) for p in c["paragraphs"]]
    return {
        "paragraph": min(ordinals),
        "paragraphEnd": max(ordinals),
        "paragraphOrdinals": sorted(ordinals),
        "originalCoordinate": block["coordinate"],
    }


def source_sections(source, analysis, work):
    """Return a complete *versioned representation*, not complete original fidelity."""
    require(type(work.get("generation")) is int and work["generation"] > 0, "generation binding unavailable")
    require(work.get("sourceSha256") == hashlib.sha256(source).hexdigest(), "original source binding changed")
    blocks, tables = original_blocks(source)
    paragraphs, spans = align(blocks, tables, analysis)
    definitions = {}
    for block in blocks:
        all_paragraphs = block["paragraphs"] + [p for c in block.get("mergeContinuations", []) for p in c["paragraphs"]]
        for paragraph in paragraphs_with_boxes(all_paragraphs):
            number = paragraph["numbering"]
            if number and number["status"] != "suppressed":
                definition = {
                    "numId": number["properties"]["numId"],
                    "abstractXml": number.pop("abstract"),
                    "instanceXml": number.pop("instance"),
                }
                reference = digest(definition)
                definitions[reference] = definition
                number["definitionSha256"] = reference
    binding = {
        "schema": SCHEMA,
        "sourceSha256": hashlib.sha256(source).hexdigest(),
        "jobSha256": digest(work),
        "generation": work["generation"],
        "providerContentSha256": hashlib.sha256(spans.content.encode()).hexdigest(),
    }
    sections = []
    for block in blocks:
        location = block_location(block)
        sections.append(
            {
                "text": render(block),
                "heading": None,
                "contentKind": "text",
                "location": location,
                "sourceStructure": {**binding, "scope": "original-main-body", **block},
            }
        )
    # Provider-only extras are included at their original extraction positions, but
    # never acquire fabricated original coordinates or list/source relationships.
    ordered = []
    for index, section in enumerate(sections):
        mapped = [p["provider"]["ordinal"] for p in section["sourceStructure"]["paragraphs"] if "provider" in p]
        if mapped:
            position = min(mapped)
        else:
            # Blank native paragraphs stay in native order relative to mapped siblings.
            following = next(
                (p["provider"]["ordinal"] for b in blocks[index + 1 :] for p in b["paragraphs"] if "provider" in p),
                len(paragraphs),
            )
            position = following - 0.5
        ordered.append((position, index, section))
    for p in paragraphs:
        if p["role"] in EXTERNAL_ROLES:
            ordered.append(
                (
                    p["ordinal"],
                    -1,
                    {
                        "text": spans.content[p["start"] : p["end"]],
                        "heading": None,
                        "contentKind": "text",
                        "location": {},
                        "sourceStructure": {
                            **binding,
                            "scope": "provider-only",
                            "role": p["role"],
                            "originalMapping": "unavailable",
                            "providerSpan": p["sourceSpan"],
                            "stringIndexType": spans.units,
                        },
                    },
                )
            )
    result = [section for _, _, section in sorted(ordered)]
    result[0]["sourceStructure"]["numberingDefinitions"] = definitions
    return result, {
        "sourceStructure": SCHEMA,
        "sourceStructureScope": "docx-main-body-with-provider-only-extras",
        "sourceStructureLimitations": LIMITATIONS,
        "sourceParagraphs": sum(len(b["paragraphs"]) for b in blocks),
        "mergedContinuationParagraphs": sum(
            len(c["paragraphs"]) for b in blocks for c in b.get("mergeContinuations", [])
        ),
        "sourceTableCells": sum(len(t["cells"]) for t in tables),
        "providerOnlyParagraphs": sum(p["role"] in EXTERNAL_ROLES for p in paragraphs),
        "directPassageToSourceMapping": "unavailable",
        "sourceStructureRendering": "XML tags/attributes describe structure; enclosed text is source text. "
        "Numbered list items retain list identity/depth with unresolved printed markers.",
    }


def validate_sections(sections, document):
    """Validate the embedded binding on every delivery path after the Blob hash check."""
    require(document.get("ingestionJob", {}).get("profile", {}).get("id") == PROFILE, "source profile binding differs")
    expected = {
        "schema": SCHEMA,
        "generation": document["activeGeneration"],
        "sourceSha256": document["sha256"],
        "jobSha256": digest(document["ingestionJob"]),
    }
    hashes, used_definitions = set(), set()
    definitions = sections[0].get("sourceStructure", {}).get("numberingDefinitions") if sections else None
    require(
        isinstance(definitions, dict) and all(digest(v) == k for k, v in definitions.items()),
        "numbering definition catalog unavailable or corrupt",
    )
    for section in sections:
        value = section.get("sourceStructure")
        require(
            isinstance(value, dict) and all(value.get(k) == v for k, v in expected.items()),
            "source artifact binding differs",
        )
        content_hash = value.get("providerContentSha256")
        require(
            isinstance(content_hash, str) and re.fullmatch(r"[a-f0-9]{64}", content_hash),
            "provider binding unavailable",
        )
        hashes.add(content_hash)
        if value.get("scope") == "original-main-body":
            require(section["text"] == render(value), "rendered source differs from original blocks")
            all_paragraphs = value["paragraphs"] + [
                p for c in value.get("mergeContinuations", []) for p in c["paragraphs"]
            ]
            for p in paragraphs_with_boxes(all_paragraphs):
                require("".join(p["runs"]) == p["text"], "original runs differ")
                number = p["numbering"]
                if number and number["status"] != "suppressed":
                    reference = number.get("definitionSha256")
                    require(reference in definitions, "numbering definition missing")
                    require(
                        definitions[reference]["numId"] == number["properties"]["numId"],
                        "numbering identity differs from definition",
                    )
                    used_definitions.add(reference)
            require(
                section.get("location") == block_location(value),
                "original location differs from embedded blocks",
            )
        else:
            require(
                value.get("scope") == "provider-only"
                and value.get("role") in EXTERNAL_ROLES
                and value.get("originalMapping") == "unavailable",
                "unknown source scope",
            )
    require(len(hashes) == 1, "provider source varies within artifact")
    require(set(definitions) == used_definitions, "unused numbering definition")


def evidence_structure(value):
    """Model view: preserve meaning/order, keep duplicate runs/definitions in audit storage."""
    # Source hash/schema/rendering contract are document-level fields. Original
    # coordinates remain in section.location. Do not repeat them for each cell.
    public = {k: value[k] for k in ("scope", "role", "originalMapping") if k in value}
    if "paragraphs" in value:
        paragraphs = list(paragraphs_with_boxes(value["paragraphs"]))
        if any(p["numbering"] and p["numbering"]["status"] != "suppressed" for p in paragraphs):
            public["numberingMarkers"] = "unresolved_preserved_properties"
        if any("fields" in p for p in paragraphs):
            public["fields"] = "cached-display-only"
        if "mergeContinuations" in value:
            public["mergeContinuations"] = [
                {"row": row["row"], "paragraphOrdinals": [p["ordinal"] for p in row["paragraphs"]]}
                for row in value["mergeContinuations"]
            ]
    return public
