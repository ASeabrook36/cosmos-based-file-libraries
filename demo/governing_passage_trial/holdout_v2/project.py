"""Project independently sourced HTML into citable paragraphs, preserving actual in-library link targets."""

import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from lxml import html

DIR = Path(__file__).resolve().parent
DOCS = DIR / "corpus"
SOURCES = {
    "mutual-nda.md": (
        "contract",
        "https://raw.githubusercontent.com/CommonPaper/Mutual-NDA/main/Mutual-NDA.md",
        "Common Paper, CC BY 4.0",
    ),
    "design-partner.md": (
        "contract",
        "https://raw.githubusercontent.com/CommonPaper/Design-Partner-Agreement/main/design-partner-agreement.md",
        "Common Paper, CC BY 4.0",
    ),
    "k8s-skew.html": (
        "policy",
        "https://kubernetes.io/releases/version-skew-policy/",
        "Kubernetes contributors, CC BY 4.0",
    ),
    "k8s-deprecation.html": (
        "policy",
        "https://kubernetes.io/docs/reference/deprecation-policy/",
        "Kubernetes contributors, CC BY 4.0",
    ),
    "wv-listings.html": (
        "wiki",
        "https://en.wikivoyage.org/wiki/Wikivoyage:Listings",
        "Wikivoyage contributors, CC BY-SA 4.0; author history through archived publication",
    ),
    "wv-article.html": (
        "wiki",
        "https://en.wikivoyage.org/wiki/Wikivoyage:What_is_an_article%3F",
        "Wikivoyage contributors, CC BY-SA 4.0; author history through archived publication",
    ),
}
HEADS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK = HEADS | {
    "div",
    "ul",
    "ol",
    "li",
    "p",
    "blockquote",
    "section",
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
    "aside",
    "figure",
    "figcaption",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dump(v):
    return (json.dumps(v, ensure_ascii=False, indent=2) + "\n").encode()


def plain(t):
    return re.sub(r"\s+", " ", t or "").strip()


def mdname(n):
    return Path(n).stem + ".md"


def key(u):
    p = urlsplit(u)
    return (p.netloc, unquote(p.path).rstrip("/"))


def slug(s):
    return re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", s.strip().lower()))


def markdown_projection(raw):
    blocks = []
    line_map = {}
    top = 0
    for n, line in enumerate(raw.decode().splitlines(), 1):
        if not line.strip():
            continue
        plain_line = re.sub(r"</?span(?:\s[^>]*)?>", "", line).strip()
        header = re.match(r'^(\s*)(\d+)\.\s+<span class="header_([23])">([^<]+)</span>\s*(.*)$', line)
        nda = re.match(r"^(\d+)\. \*\*([^*]+)\*\*\. (.+)$", line)
        if header:
            _, number, depth, title, text = header.groups()
            if depth == "2":
                top = int(number)
            address = number if depth == "2" else f"{top}.{number}"
            result = ["#" * int(depth) + " " + address + ". " + title] + (
                [re.sub(r"</?span(?:\s[^>]*)?>", "", text).strip()] if text else []
            )
        elif nda:
            result = ["## " + nda[1] + ". " + nda[2], re.sub(r"</?span(?:\s[^>]*)?>", "", nda[3])]
        elif re.fullmatch(r"\d+\. [A-Za-z &]+", plain_line):
            result = ["## " + plain_line]
        else:
            result = [plain_line]
        for v in result:
            if blocks:
                blocks.append("")
            blocks.append(v)
            line_map[str(len(blocks))] = n
    return ("\n".join(blocks) + "\n").encode(), line_map


def render():
    bodies = {}
    anchors = {}
    metadata = {}
    pathmap = {key(u): k for k, (_, u, _) in SOURCES.items()}
    for name, (genre, url, rights) in SOURCES.items():
        raw = (DIR / "originals" / name).read_bytes()
        r = dict(
            document=mdname(name), genre=genre, url=url, attribution=rights, upstream=name, originalSHA256=sha(raw)
        )
        metadata[name] = r
        if name.endswith(".md"):
            bodies[name] = raw
            continue
        x = html.fromstring(raw)
        wiki = genre == "wiki"
        selector = (
            '//*[@id="mw-content-text"]/div[contains(@class,"mw-parser-output")]'
            if wiki
            else '//main/div[@class="td-content"]'
        )
        body = x.xpath(selector)[0]
        if wiki:
            h = html.Element("h1")
            h.text = plain(x.xpath('//*[@id="firstHeading"]')[0].text_content())
            body.insert(0, h)
            r["permanentLink"] = urljoin(url, x.xpath('//*[@id="t-permalink"]/a/@href')[0])
        for el in body.xpath(
            './/style|.//script|.//noscript|.//link|.//nav|.//figure|.//sup[contains(@class,"reference")]|.//*[contains(@class,"mw-editsection") or contains(@class,"noprint") or contains(@class,"td-feedback") or contains(@class,"td-page-meta") or contains(@class,"feedback--")]'
        ):
            el.drop_tree()
        bodies[name] = body
        headings = {}
        seen = {}
        for el in body.iter():
            if el.tag not in HEADS:
                continue
            t = plain(el.text_content())
            base = slug(t)
            mult = seen.get(base, 0)
            seen[base] = mult + 1
            if ref := el.get("id"):
                headings[ref] = base + (f"-{mult}" if mult else "")
        anchors[name] = headings

    def chunks(el):
        if not isinstance(el.tag, str):
            return
        if el.tag in HEADS:
            yield "#" * int(el.tag[1]) + " " + plain(el.text_content())
            return
        if el.tag == "pre":
            yield from (l for l in el.text_content().splitlines() if l.strip())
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

    corpus = {}
    for name, body in bodies.items():
        if isinstance(body, bytes):
            out, mapping = markdown_projection(body)
            metadata[name]["projectionLineToOriginalLine"] = mapping
        else:
            url = SOURCES[name][1]
            kept = []
            for el in body.xpath(".//a[@href]"):
                if any(z.tag in HEADS for z in el.iterancestors()):
                    continue
                href = el.get("href")
                absolute, fragment = urldefrag(urljoin(url, href))
                target = pathmap.get(key(absolute))
                label = plain(el.text_content())
                if not target or not label:
                    continue
                if fragment and not (anchor := anchors.get(target, {}).get(unquote(fragment))):
                    continue
                link = (mdname(target) if target != name or not fragment else "") + ("#" + anchor if fragment else "")
                if not link:
                    continue
                tail = el.tail
                for child in list(el):
                    el.remove(child)
                el.text = f"[{label}]({link})"
                el.tail = tail
                kept.append({"visible": label, "authoredHref": href, "localTarget": link})
            out = ("\n\n".join(chunks(body)) + "\n").encode()
            metadata[name]["preservedLocalLinks"] = kept
            metadata[name]["sourceHeadingIDs"] = anchors[name]
        corpus[mdname(name)] = out
        metadata[name]["projectionSHA256"] = sha(out)
    return corpus, list(metadata.values())


def main():
    corpus, provenance = render()
    files = {DOCS / p: b for p, b in corpus.items()}
    files[DIR / "provenance.json"] = dump(provenance)
    if "--verify" in sys.argv:
        assert all(p.read_bytes() == b for p, b in files.items())
        for p, h in json.loads((DIR / "lock.json").read_bytes()).items():
            assert sha((DIR / p).read_bytes()) == h, p
    else:
        for p, b in files.items():
            p.write_bytes(b)


if __name__ == "__main__":
    main()
