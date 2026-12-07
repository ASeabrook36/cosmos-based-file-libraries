"""Verify the frozen Markdown corpus and original-evidence bindings offline."""

import hashlib
import json
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path

PROVENANCE = Path(__file__).resolve().parent
DEMO = PROVENANCE.parent


def read_json(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ManualText(HTMLParser):
    """Collect visible source text from the two original manual body regions."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.pieces = []

    def handle_starttag(self, tag, attrs):
        if tag == "div" and (self.depth or dict(attrs).get("id") in {"header", "content"}):
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.pieces.append(data)


def compact(parts):
    return "".join("".join(parts).replace("\u200b", "").split())


def markdown_text(lines):
    code_block = False
    pieces = []
    for line in lines:
        if line == "```":
            code_block = not code_block
            continue
        if not code_block:
            line = re.sub(r"^(?:#{1,6} |[0-9]+\. |- )", "", line)
            line = re.sub(r"^\*\*(.*)\*\*$", r"\1", line)
        pieces.append(line)
    assert not code_block
    return compact(pieces)


def check():
    evaluation = DEMO / "evaluation"
    manifest_path = evaluation / "manifest.json"
    manifest = read_json(manifest_path)
    gold = read_json(evaluation / "gold.json")
    receipt = read_json(PROVENANCE / "verification.json")
    mapping = read_json(PROVENANCE / "html-lines.json")
    sources = read_json(PROVENANCE / "sources.json")
    assert digest(manifest_path.read_bytes()) == receipt["manifestSHA256"]
    for path, key in [
        (evaluation / "gold.json", "goldSHA256"),
        (evaluation / "questions.json", "questionsSHA256"),
        (PROVENANCE / "sources.json", "provenanceSHA256"),
        (PROVENANCE / "git-originals.zip", "originalBundleSHA256"),
    ]:
        assert digest(path.read_bytes()) == manifest[key], path
    assert set(manifest["documents"]) == {p.name for p in (DEMO / "corpus").glob("*.md")}
    library = {}
    with zipfile.ZipFile(PROVENANCE / "git-originals.zip") as originals:
        for source in sources:
            name = source["file"]
            markdown = (DEMO / "corpus" / name).read_bytes()
            assert digest(markdown) == source["sha256"] == manifest["documents"][name], name
            lines = markdown.decode().splitlines()
            original = originals.read(f"html/{Path(name).stem}.html")
            assert digest(original) == source["htmlSha256"]
            assert digest(originals.read(f"asciidoc/{Path(name).stem}.adoc")) == source["asciidocSha256"]
            extracted = ManualText()
            extracted.feed(original.decode())
            original_text = compact(extracted.pieces)
            assert markdown_text(lines) == original_text, name
            assert len(lines) == len(mapping[name]) == source["lines"]
            assert len(original_text) == receipt["documents"][name]["originalVisibleCharactersIgnoringSpacing"]
            library[name] = lines
    assert [{k: case[k] for k in ("id", "question")} for case in gold] == read_json(evaluation / "questions.json")
    checked = 0
    for case in gold:
        for claim in case["claims"]:
            for evidence in claim["evidence"]:
                start, end = evidence["start"], evidence["end"]
                lines = library[evidence["file"]]
                assert 1 <= start <= end <= len(lines)
                assert evidence["quote"] == "\n".join(lines[start - 1 : end]), claim["id"]
                checked += 1
        if case["unanswerable"]:
            for query in case["absenceCheck"]["queries"]:
                found = {
                    name: [i for i, line in enumerate(lines, 1) if query.casefold() in line.casefold()]
                    for name, lines in library.items()
                }
                expected = receipt["absences"][case["id"]]["corpusKeywordTrace"][query]
                assert {k: v for k, v in found.items() if v} == expected
    assert len(gold) == receipt["questions"] and checked == receipt["evidenceRanges"]
    print(f"Verified {len(library)} complete manuals, {len(gold)} held-out questions and {checked} source ranges.")


if __name__ == "__main__":
    check()
