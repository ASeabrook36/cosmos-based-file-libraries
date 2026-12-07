"""Ingest complete unseen HTML using generic semantic elements, emitting traceable source fragments."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from lxml import html

SKIP = {"script", "style", "template", "nav", "form", "footer", "noscript", "svg", "iframe", "button", "head"}
BLOCK = {"p", "li", "dt", "dd", "caption", "figcaption", "pre", "address", "blockquote", "td", "th"}
HEAD = re.compile(r"h[1-6]\Z")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def plain(node):
    return " ".join("".join(node.itertext()).split())


def project(file):
    raw = file.read_bytes()
    tree = html.document_fromstring(raw)
    title = next(iter(tree.xpath("//title")), None)
    output = []
    mapping = []

    def add(s, node):
        if s.strip():
            output.append(s.strip())
            mapping.append(dict(xpath=node.getroottree().getpath(node), sourceLine=node.sourceline))

    if title is not None:
        add("# " + plain(title), title)
    main = tree.xpath("//main | //*[@role='main']")
    roots = [n for n in main if not any(p in main for p in n.iterancestors())] or tree.xpath("//body")

    def visit(node):
        tag = node.tag
        if not isinstance(tag, str) or tag in SKIP or node.get("aria-hidden") == "true" or "hidden" in node.attrib:
            return
        if HEAD.fullmatch(tag):
            add("#" * int(tag[1]) + " " + plain(node), node)
            return
        if tag == "tr" and not node.xpath(".//table"):
            cells = [plain(c) for c in node if c.tag in ("td", "th")]
            if any(cells):
                add("| " + " | ".join(cells) + " |", node)
            return
        if tag == "pre":
            for line in node.text_content().splitlines():
                add(line, node)
            return
        children = [c for c in node if isinstance(c.tag, str)]
        if not children:
            if tag not in {"img", "br", "hr", "input"}:
                add(plain(node), node)
            return
        if tag in BLOCK and not any(
            n.tag in BLOCK | {"ul", "ol", "table", "tr", "div"} or HEAD.fullmatch(n.tag or "")
            for n in node.iterdescendants()
            if isinstance(n.tag, str)
        ):
            text = plain(node)
            if (
                len(text) < 98
                and children
                and all(c.tag in ("strong", "b") for c in children)
                and normtext(node.text) == ""
            ):
                add("## " + text, node)
            else:
                add(text, node)
            return
        if node.text and node.text.strip():
            add(node.text, node)
        for c in children:
            visit(c)
            if c.tail and c.tail.strip():
                add(c.tail, c)

    for root in roots:
        visit(root)
    return output, mapping, sha(raw)


def normtext(s):
    return " ".join((s or "").split())


def run(originals, out):
    corpus = out / "corpus"
    corpus.mkdir(exist_ok=True, parents=True)
    proj = {}
    for p in sorted(originals.iterdir()):
        if p.suffix not in {".xhtml", ".html", ".htm"}:
            continue
        lines, mapping, source_sha = project(p)
        name = p.name + ".md"
        buf = ("\n".join(lines) + "\n").encode()
        (corpus / name).write_bytes(buf)
        proj[name] = {"file": p.name, "originalSHA256": source_sha, "textSHA256": sha(buf), "lines": mapping}
    (out / "source-map.json").write_text(json.dumps(proj, indent=2) + "\n")
    return proj


def remap(fixture, out, proj):
    previous = json.loads((fixture / "source-map.json").read_bytes())
    gold = json.loads((fixture / "gold.json").read_bytes())
    lookup = defaultdict(list)
    for doc, data in proj.items():
        for n, row in enumerate(data["lines"], 1):
            lookup[data["file"], row["xpath"]].append((doc, n))
    failed = []
    for q in gold:
        for fact in q["facts"]:
            new = []
            for alternative in [fact["evidence"]] + fact.get("alternatives", []):
                mapped = []
                ok = True
                for s in alternative:
                    for n in range(s["start_line"], s["end_line"] + 1):
                        old = previous[s["document"]].get(str(n))
                        if not old:
                            continue
                        matches = lookup[old[0], old[2]]
                        if not matches:
                            ok = False
                        for doc, m in matches:
                            item = {"document": doc, "start_line": m, "end_line": m}
                            if item not in mapped:
                                mapped.append(item)
                if ok and mapped:
                    new.append(mapped)
            fact["originalEvidence"] = fact["evidence"]
            fact["evidence"] = new[0] if new else []
            fact["alternatives"] = new[1:]
            if not new:
                failed.append(q["id"])
    (out / "gold.json").write_text(json.dumps(gold, indent=2) + "\n")
    (out / "mapping-coverage.json").write_text(
        json.dumps({"questions": len(gold), "unmappedFactQuestions": failed}, indent=2) + "\n"
    )
    print(
        len(proj), "original files;", len(gold), "unchanged questions;", len(failed), "facts without an exact DOM match"
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fixture", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    a = cli.parse_args()
    proj = run(a.fixture / "originals", a.out)
    remap(a.fixture, a.out, proj)


if __name__ == "__main__":
    main()
