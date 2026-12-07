"""Rebuild source-mapped reading copies from an archived, question-independent selection of public documents."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
ORIGINALS = ROOT / "originals"
ITEMS = {
    "emma": (
        "fiction",
        "Emma, Chapters I–II",
        ["emma-1.xhtml", "emma-2.xhtml"],
        "//body",
        "Jane Austen / Standard Ebooks; public domain (USA), Standard Ebooks editions CC0.",
    ),
    "persuasion": (
        "fiction",
        "Persuasion, Chapters I–II",
        ["persuasion-1.xhtml", "persuasion-2.xhtml"],
        "//body",
        "Jane Austen / Standard Ebooks; public domain (USA), Standard Ebooks editions CC0.",
    ),
    "vermont-storm": (
        "incident",
        "",
        ["storm-btv.html"],
        '(//*[@class="cms-content"])[1]/div',
        "U.S. National Weather Service, Burlington.",
    ),
    "iowa-storm": (
        "incident",
        "",
        ["storm-iowa.html"],
        '(//*[@class="cms-content"])[last()]',
        "U.S. National Weather Service, Des Moines.",
    ),
    "annual-leave": (
        "policy",
        "",
        ["pol-annual.html"],
        '//*[@id="main-main-content"]//h2/..',
        "U.S. Office of Personnel Management.",
    ),
    "travel-time": (
        "policy",
        "",
        ["pol-travel.html"],
        '//*[@id="main-main-content"]//h2/..',
        "U.S. Office of Personnel Management.",
    ),
    "uk-prices-january": (
        "economics",
        "",
        ["ons-jan.html"],
        '//main//div[@class="section__content--markdown"]',
        "Office for National Statistics. Contains public sector information licensed under the Open Government "
        "Licence v3.0.",
    ),
    "uk-prices-february": (
        "economics",
        "",
        ["ons-feb.html"],
        '//main//div[@class="section__content--markdown"]',
        "Office for National Statistics. Contains public sector information licensed under the Open Government "
        "Licence v3.0.",
    ),
    "using-testpypi": (
        "guide",
        "",
        ["testpypi.html"],
        "//article",
        "Python Packaging Authority, Python Packaging User Guide. CC BY-SA 3.0.",
    ),
    "packaging-projects": (
        "guide",
        "",
        ["packages.html"],
        "//article",
        "Python Packaging Authority, Python Packaging User Guide. CC BY-SA 3.0.",
    ),
    "registering-a-work": ("application", "", ["copyright-register.html"], "//main", "U.S. Copyright Office."),
    "preregistration": ("application", "", ["copyright-prereg.html"], "//main", "U.S. Copyright Office."),
}
SKIP = {"script", "style", "svg", "img", "iframe", "nav", "noscript", "button", "form", "headerlink"}
BLOCK = {"p", "li", "dd", "dt", "figcaption", "caption", "blockquote", "pre", "td", "th"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def plain(node):
    return " ".join("".join(node.itertext()).split()).strip()


def out(path, data, verify):
    if verify:
        assert path.read_bytes() == data, path
    else:
        path.write_bytes(data)


def render(slug, title, inputs, xpath, verify):
    lines, locs = [], {}

    def add(s, n):
        if not s.strip():
            return
        lines.append(s)
        locs[str(len(lines))] = [filename, n.sourceline, n.getroottree().getpath(n)]

    def walk(n):
        if not isinstance(n.tag, str) or n.tag in SKIP:
            return
        t = n.tag
        if t in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            if s := plain(n):
                add("#" * int(t[1]) + " " + s, n)
            return
        if t == "tr" and not n.xpath(".//table") and not n.xpath(".//p"):
            cells = [plain(c) for c in n.xpath("./td|./th")]
            if any(cells):
                add("| " + " | ".join(cells) + " |", n)
            return
        if t == "pre":
            for ln in n.text_content().strip().splitlines():
                add("    " + ln.rstrip(), n)
            return
        if t in BLOCK and not n.xpath(".//p|.//table|.//ul|.//ol|.//dd|.//pre|.//blockquote"):
            s = plain(n)
            if slug == "vermont-storm" and (re.match(r"^Section [0-9]:", s) or s in {"Summary", "References"}):
                add("## " + s, n)
            elif slug == "iowa-storm" and n.xpath("./strong") and len(s) < 65:
                add("## " + s, n)
            elif s not in {"Back to table of contents", "Download this table", "Download this chart", "Back to top"}:
                add(("- " if t == "li" else "") + s, n)
            return
        if t in BLOCK and n.text and n.text.strip():
            add(" ".join(n.text.split()), n)
        for c in n:
            walk(c)

    for filename in inputs:
        d = html.fromstring((ORIGINALS / filename).read_bytes(), parser=html.HTMLParser(encoding="utf-8"))
        selector = d.xpath(xpath)
        assert selector, (filename, xpath)
        for a in d.xpath('//*[contains(concat(" ",@class," ")," headerlink ") or @aria-hidden="true"]'):
            a.drop_tree()
        if not lines:
            if title:
                add("# " + title, d.xpath("//title")[0])
            elif slug in {"vermont-storm", "iowa-storm"}:
                n = d.xpath('//*[@class="location-pagetitle"]')[0]
                add("# " + plain(n), n)
            elif slug.startswith("uk-prices"):
                n = d.xpath("//h1")[0]
                add("# " + plain(n), n)
        for n in selector:
            walk(n)
    result = "\n\n".join(lines) + "\n"
    locs = {str(int(k) * 2 - 1): v for k, v in locs.items()}
    out(CORPUS / (slug + ".md"), result.encode(), verify)
    return locs


def main(verify):
    urls = json.loads((ORIGINALS / "urls.json").read_text())
    inventory = []
    mapping = {}
    for slug, (genre, title, inputs, xpath, rights) in ITEMS.items():
        doc = slug + ".md"
        mapping[doc] = render(slug, title, inputs, xpath, verify)
        raw = (CORPUS / doc).read_bytes()
        inventory.append(
            dict(
                document=doc,
                genre=genre,
                url=urls[inputs[0]],
                attribution=rights,
                projectionSHA256=digest(raw),
                words=len(raw.decode().split()),
                lines=len(raw.decode().splitlines()),
                sources=[
                    dict(filename=n, url=urls[n], originalSHA256=digest((ORIGINALS / n).read_bytes())) for n in inputs
                ],
            )
        )
    for name, value in [("provenance.json", {"sources": inventory}), ("source-map.json", mapping)]:
        out(ROOT / name, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode(), verify)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--verify", action="store_true")
    main(a.parse_args().verify)
