"""Read authored Word outline levels without modifying source paragraphs."""

from __future__ import annotations

import re

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


def is_flat_heading_name(name: str | None) -> bool:
    """Style names historically treated as headings by the flat text and image readers."""
    return name == "Title" or (name or "").startswith("Heading")


class DocxOutline:
    """Resolve direct paragraph properties, then style ancestry, then document defaults."""

    def __init__(self, document):
        defaults = document.styles.element.find(qn("w:docDefaults"))
        props = None if defaults is None else defaults.find(qn("w:pPrDefault"))
        self._defaults = None if props is None else props.find(qn("w:pPr"))
        self._styles = {}

    def _style(self, paragraph: Paragraph):
        key = paragraph._p.style
        if key not in self._styles:
            style = paragraph.style
            name = style.name if style is not None else ""
            chain = []
            seen = set()
            while style is not None:
                if style.style_id in seen:
                    raise ValueError("cyclic paragraph style ancestry")
                seen.add(style.style_id)
                chain.append(("style:" + style.style_id, style.element.pPr))
                style = style.base_style
            self._styles[key] = (name or "", chain)
        return self._styles[key]

    def authored(self, paragraph: Paragraph) -> dict | None:
        _, chain = self._style(paragraph)
        for origin, props in [("paragraph", paragraph._p.pPr), *chain, ("document-default", self._defaults)]:
            if props is None:
                continue
            levels = props.findall(qn("w:outlineLvl"))
            if not levels:
                continue
            if len(levels) != 1:
                raise ValueError("ambiguous authored outline level")
            value = levels[0].get(qn("w:val"))
            if value is None or not re.fullmatch("[0-9]", value):
                raise ValueError("invalid authored outline level")
            # OOXML uses zero-based heading levels. 9 explicitly sets body text
            # and takes precedence over an inherited heading or its style name.
            return {"level": None if value == "9" else int(value) + 1, "origin": origin}
        return None

    def level(self, paragraph: Paragraph, *, flat_extraction: bool = False) -> int | None:
        """Prefer the authored level; preserve each native reader's prior style-name fallback."""
        try:
            meta = self.authored(paragraph)
            if meta is not None:
                return meta["level"]
            name, _ = self._style(paragraph)
        except ValueError:
            # A damaged outline should not prevent these text readers from
            # extracting an otherwise readable document. The strict granular
            # reader calls authored() directly and still validates its input.
            name = paragraph.style.name if paragraph.style is not None else ""
        heading = re.fullmatch(r"Heading ([1-9])", name or "")
        if heading:
            return int(heading[1])
        if flat_extraction and is_flat_heading_name(name):
            return 1
        return None
