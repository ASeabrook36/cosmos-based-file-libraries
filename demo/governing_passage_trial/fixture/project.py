"""Project the pinned original documents using only their visible, source-authored structure."""

import hashlib
import json
import re
import sys
from pathlib import Path

from lxml import html

DIR = Path(__file__).resolve().parent
ORIGINALS = DIR / "originals"
DOCS = DIR / "corpus"
SOURCES = {
    "bonterms-cloud.md": (
        "contract",
        "https://raw.githubusercontent.com/Bonterms/Cloud-Terms/main/Cloud-Terms.md",
        "Bonterms, CC BY 4.0",
    ),
    "bonterms-services.md": (
        "contract",
        "https://raw.githubusercontent.com/Bonterms/Professional-Services-Agreement/main/Professional-Services-Agreement%20V1.2.md",
        "Bonterms, CC BY 4.0",
    ),
    "pep-0387.html": ("policy", "https://peps.python.org/pep-0387/", "PEP authors, public domain or CC0-1.0"),
    "pep-0013.html": ("policy", "https://peps.python.org/pep-0013/", "PEP authors, public domain or CC0-1.0"),
    "help-redirects.html": (
        "wiki",
        "https://www.mediawiki.org/wiki/Help:Redirects/en",
        "MediaWiki contributors, Public Domain Help Pages",
    ),
    "help-subpages.html": (
        "wiki",
        "https://www.mediawiki.org/wiki/Help:Subpages/en",
        "MediaWiki contributors, Public Domain Help Pages",
    ),
}
BLOCK = {
    "div",
    "ul",
    "ol",
    "li",
    "p",
    "blockquote",
    "section",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "dl",
    "dt",
    "dd",
    "pre",
    "table",
    "tr",
    "tbody",
    "thead",
    "th",
    "td",
    "figure",
    "figcaption",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dump(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def plain(text):
    return re.sub(r"\s+", " ", text or "").strip()


def chunks(el):
    if not isinstance(el.tag, str):
        return
    if el.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        yield "#" * int(el.tag[1]) + " " + plain(el.text_content())
        return
    if el.tag == "pre":
        yield from (line for line in el.text_content().splitlines() if line.strip())
        return
    acc = el.text or ""
    for child in el:
        if child.tag in BLOCK:
            if out := plain(acc):
                yield out
            yield from chunks(child)
            acc = child.tail or ""
        elif isinstance(child.tag, str):
            acc += child.text_content() + (child.tail or "")
        else:
            acc += child.tail or ""
    if out := plain(acc):
        yield out


def projected(name, raw):
    if name.endswith(".md"):
        return raw
    x = html.fromstring(raw)
    wiki = name.startswith("help-")
    if wiki:
        body = x.xpath('//*[@id="mw-content-text"]/div[contains(@class,"mw-parser-output")]')[0]
        title = plain(x.xpath('//*[@id="firstHeading"]')[0].text_content())
    else:
        body = x.xpath('//*[@id="pep-content"]')[0]
    remove = './/style|.//script|.//noscript|.//link|.//figure|.//sup[contains(@class,"reference")]|.//*[contains(@class,"mw-editsection") or contains(@class,"mw-pt-languages") or contains(@class,"template-pd-help-page") or contains(@class,"headerlink") or contains(@class,"rfc2822") or @id="contents"]'
    for el in body.xpath(remove):
        el.drop_tree()
    blocks = (["# " + title] if wiki else []) + list(chunks(body))
    return ("\n\n".join(blocks) + "\n").encode()


def main():
    verify = "--verify" in sys.argv
    sources = []
    for name, (genre, url, rights) in SOURCES.items():
        raw = (ORIGINALS / name).read_bytes()
        path = DOCS / (Path(name).stem + ".md")
        out = projected(name, raw)
        if verify:
            assert out == path.read_bytes(), name
        else:
            path.write_bytes(out)
        r = dict(
            document=path.name,
            genre=genre,
            url=url,
            attribution=rights,
            upstream=name,
            originalSHA256=sha(raw),
            projectionSHA256=sha(out),
        )
        if genre == "wiki":
            tree = html.fromstring(raw)
            r["permanentLink"] = tree.xpath('//*[@id="t-permalink"]/a/@href')[0]
        sources.append(r)
    obj = dict(
        sources=sources,
        projection="Bonterms Markdown is byte-identical. For PEP and MediaWiki HTML, keep the English article body in reading order with heading levels, source paragraphs and listed items; remove navigation, render-only metadata, table of contents, figures, footnote markers, and edit controls. Collapse intra-paragraph whitespace. Archived full original HTML and per-document SHA256 retained.",
        grouping="All six documents searched together. All terms and exceptions apply to their cited source scope.",
    )
    if verify:
        assert dump(obj) == (DIR / "provenance.json").read_bytes()
    else:
        (DIR / "provenance.json").write_bytes(dump(obj))
    if verify:
        for path, digest in json.loads((DIR / "lock.json").read_bytes()).items():
            assert sha((DIR / path).read_bytes()) == digest, path


if __name__ == "__main__":
    main()
