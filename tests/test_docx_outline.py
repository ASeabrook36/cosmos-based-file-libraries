"""Authored Word outline metadata survives both DOCX ingestion entry points."""

import io

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from fli.chunking import ApproxTokenizer, Chunker
from fli.extraction import extract
from fli.structural_enrichment import source_structure


def outline(props, level):
    element = OxmlElement("w:outlineLvl")
    element.set(qn("w:val"), str(level))
    props.append(element)


async def test_document_outline_resolves_custom_styles_and_overrides_without_moving_source():
    doc = Document()
    clause = doc.styles.add_style("Contract clause", WD_STYLE_TYPE.PARAGRAPH)
    outline(clause.element.get_or_add_pPr(), 1)
    derived = doc.styles.add_style("Contract clause continuation", WD_STYLE_TYPE.PARAGRAPH)
    derived.base_style = clause
    doc.add_paragraph("Exit Plan", derived)
    doc.add_paragraph("Review every six months.")
    sub = doc.add_paragraph("Required items", derived)
    outline(sub._p.get_or_add_pPr(), 2)
    body = doc.add_paragraph("This stays in the list.", derived)
    outline(body._p.get_or_add_pPr(), 9)
    table = doc.add_table(rows=1, cols=1)
    cell = table.cell(0, 0).paragraphs[0]
    cell.style = derived
    cell.add_run("Cell text is not a document boundary.")
    doc.add_paragraph("Termination Assistance", clause)
    doc.add_paragraph("Give written notice.")
    stream = io.BytesIO()
    doc.save(stream)
    data = stream.getvalue()

    flat = await extract(data, filename="terms.docx")
    assert flat.outcome == "ok"
    assert [(s.heading, s.location["paragraph"]) for s in flat.sections] == [
        ("Exit Plan", 2),
        ("Required items", 4),
        ("Termination Assistance", 7),
    ]
    assert flat.sections[1].text == "This stays in the list.\nCell text is not a document boundary."

    sections, graph = source_structure(data, "d", "terms.docx", "docx")
    assert [(n["title"], n["parentId"]) for n in graph["nodes"]] == [
        ("terms.docx", None),
        ("Exit Plan", "n0"),
        ("Required items", "n1"),
        ("Termination Assistance", "n0"),
    ]
    assert [(s.location["paragraph"], s.location["nodeId"]) for s in sections] == [
        (1, "n1"),
        (2, "n1"),
        (3, "n2"),
        (4, "n2"),
        (5, "n2"),
        (6, "n3"),
        (7, "n3"),
    ]
    source = "".join(s.text for s in sections)
    assert all(source[b["start"] : b["end"]] == b["text"] for b in graph["blocks"])


async def test_missing_outline_preserves_named_style_fallback_but_explicit_body_wins():
    doc = Document()
    heading = doc.styles["Heading 1"]
    props = heading.element.get_or_add_pPr()
    props.remove(props.find(qn("w:outlineLvl")))
    doc.add_paragraph("Named heading", heading)
    p = doc.add_paragraph("Ordinary text despite style name", heading)
    outline(p._p.get_or_add_pPr(), 9)
    doc.add_paragraph("Document title", "Title")
    doc.add_paragraph("More text.")
    stream = io.BytesIO()
    doc.save(stream)

    flat = await extract(stream.getvalue(), filename="styles.docx")
    assert [(s.heading, s.text) for s in flat.sections] == [
        ("Named heading", "Ordinary text despite style name"),
        ("Document title", "More text."),
    ]
    _, graph = source_structure(stream.getvalue(), "d", "styles.docx", "docx")
    assert [n["title"] for n in graph["nodes"]] == ["styles.docx", "Named heading"]


async def test_adjacent_and_trailing_clause_headings_remain_searchable_once_per_paragraph():
    doc = Document()
    clause = doc.styles.add_style("Contract clause", WD_STYLE_TYPE.PARAGRAPH)
    outline(clause.element.get_or_add_pPr(), 1)
    doc.add_paragraph("Supplier must give notice.", clause)
    doc.add_paragraph("Payment terms", clause)
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Payment is due within 45 days."
    doc.add_paragraph("This obligation survives.", clause)
    stream = io.BytesIO()
    doc.save(stream)

    flat = await extract(stream.getvalue(), filename="contract.docx")
    chunks = Chunker(ApproxTokenizer()).chunk(flat.sections)
    assert [(c.text, c.location["paragraph"]) for c in chunks] == [
        ("Supplier must give notice.", 1),
        ("Payment terms\nPayment is due within 45 days.", 3),
        ("This obligation survives.", 4),
    ]


def test_structured_heading_paragraph_keeps_source_and_chunk_label_without_repeating_its_text():
    doc = Document()
    clause = doc.styles.add_style("Clause", WD_STYLE_TYPE.PARAGRAPH)
    clause.base_style = doc.styles["Heading 2"]
    title = "The supplier must provide the following records"
    doc.add_paragraph(title, clause)
    doc.add_paragraph("Deliver the signed copy.")
    stream = io.BytesIO()
    doc.save(stream)
    sections, _ = source_structure(stream.getvalue(), "d", "contract.docx", "docx")
    assert sections[0].heading == title and sections[0].text == title + "\n"
    for limit in (4, 64):
        chunks = Chunker(ApproxTokenizer(), heading_max=limit).chunk(sections)
        assert chunks[0].text == title
        assert chunks[0].heading == " ".join(title.split()[:limit])
        assert chunks[0].location == sections[0].location
        assert chunks[1].text.endswith("Deliver the signed copy.")


async def test_figure_only_heading_compatibility_keeps_parent_and_clause_above_skipped_image():
    from PIL import Image

    from fli.images import collect_visuals

    icon = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(icon, "PNG")
    doc = Document()
    clause = doc.styles.add_style("Contract clause", WD_STYLE_TYPE.PARAGRAPH)
    clause.base_style = doc.styles["Heading 2"]
    doc.add_heading("Financial terms", 1)
    doc.add_paragraph("Supplier shall pay within 30 days.", clause)
    doc.add_picture(io.BytesIO(icon.getvalue()))
    doc.add_heading("Figure overview", 1)
    doc.add_picture(io.BytesIO(icon.getvalue()))
    stream = io.BytesIO()
    doc.save(stream)
    data = stream.getvalue()

    assert collect_visuals(data, "contract.docx") == ([], 2)
    flat = await extract(data, filename="contract.docx")
    assert [(s.text, s.location["paragraph"]) for s in flat.sections] == [
        ("Financial terms", 1),
        ("Supplier shall pay within 30 days.", 2),
    ]
