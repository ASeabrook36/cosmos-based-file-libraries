from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from demo.library_transfer.workspace_build.intake import digest
from demo.library_transfer.workspace_transfer import pages


def record(path):
    data = path.read_bytes()
    return dict(bytes=len(data), sha256=digest(data), source_id="example", path=path.name)


def test_native_physical_page_and_local_offsets(tmp_path):
    p = tmp_path / "original.pdf"
    pdf = PdfWriter()
    page = pdf.add_blank_page(width=320, height=120)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 18 Tf 10 50 Td (Original native heading) Tj ET")
    page[NameObject("/Contents")] = pdf._add_object(content)
    with p.open("wb") as fp:
        pdf.write(fp)
    payload = pages.read_media(record(p), p)
    assert len(payload["pages"]) == 1 and not payload["pages"][0].get("ocrStatus")
    assert payload["atoms"][0]["text"].strip() == "Original native heading"
    assert pages.verify(p, payload)["kinds"] == {"pdfLine": 1}


@pytest.mark.skipif(
    not (pages.LANG / "eng.traineddata").exists(), reason="Local OCR test requires installed English recognition data"
)
def test_ocr_reopens_the_same_original_pixels(tmp_path):
    font = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
    if not font.exists():
        pytest.skip("Local OCR fixture needs a TrueType font")
    img = Image.new("RGB", (650, 170), "white")
    d = ImageDraw.Draw(img)
    d.text((25, 55), "Original meeting 2030", fill="black", font=ImageFont.truetype(str(font), 35))
    for suffix in ["png", "pdf"]:
        p = tmp_path / ("original." + suffix)
        img.save(p)
        payload = pages.read_media(record(p), p)
        assert payload["pages"][0]["ocrStatus"] == "recognized" and not payload["errors"]
        assert any("Original" in a["text"] for a in payload["atoms"])
        assert pages.verify(p, payload)["kinds"]["ocrLine"] >= 1
