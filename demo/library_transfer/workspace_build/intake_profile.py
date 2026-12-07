"""Describe mixed source content before search: no user questions, answers, or lookup outputs."""

import gzip
import json
import re
from collections import Counter, defaultdict

from .intake import RECORDS, wire

ROOT = RECORDS / "workspace-build"
WORD = re.compile(r"[A-Za-z0-9\u00c0-\u024f]+(?:['’][A-Za-z]+)?")
HAN = re.compile(r"[\u3400-\u9fff]")
END = re.compile(r"[.?!。！？](?:\s|$)|[。！？]")
BODY = {"line", "paragraph"}


def substantial(a, minimum=12):
    """A sentence end and 12 word-equivalents; count two Han glyphs to one unit."""
    t = a["text"]
    if not END.search(t) or t.lstrip().startswith(("#", "|", "```", "http://", "https://")):
        return False
    return len(WORD.findall(t)) + len(HAN.findall(t)) // 2 >= minimum


def classify(p):
    atoms = p["atoms"]
    grids = defaultdict(lambda: defaultdict(set))
    json_keys = defaultdict(set)
    counts = Counter(a["kind"] for a in atoms)
    for a in atoms:
        loc = a["location"]
        if a["kind"] in ("cell", "table_header") and "row" in loc and "column" in loc:
            grid = (loc["type"], loc.get("part", ""), loc.get("table", ""), loc.get("sheet", ""))
            grids[grid][loc["row"]].add(loc["column"])
        if a["kind"] == "key" and loc["type"] == "json":
            obj = loc["pointer"].rsplit("/", 1)[0]
            json_keys[obj].add(a["text"])
    tables = any(sum(len(cols) >= 2 for cols in rows.values()) >= 2 for rows in grids.values())
    objects = any(len(keys) >= 3 for keys in json_keys.values())
    named_fields = sum(a["kind"] == "key" and a["location"]["type"] == "text" for a in atoms) >= 3
    headings = counts["heading"] >= 2
    features = [
        k
        for k, active in [
            ("grid", tables),
            ("record", objects),
            ("labeledFields", named_fields),
            ("headings", headings),
        ]
        if active
    ]
    counts_prose = {str(n): sum(a["kind"] in BODY and substantial(a, n) for a in atoms) for n in [8, 12, 24]}
    bare = sum(a["kind"] in BODY and not a["context"] and substantial(a) for a in atoms)
    embedded = sum(a["kind"] in ("cell", "value") and substantial(a) for a in atoms)
    return dict(
        id=p["id"],
        path=p["path"],
        format=p["format"],
        features=features,
        prose=counts_prose,
        outsideAnyHeader=bare,
        insideCellsOrValues=embedded,
        atoms=dict(counts),
    )


def summarize(files):
    def count(pred):
        return sum(pred(r) for r in files)

    metrics = dict(
        files=len(files),
        surface=count(lambda r: bool(r["features"])),
        strongGridOrRecord=count(lambda r: bool({"grid", "record"} & set(r["features"]))),
        prose=count(lambda r: r["prose"]["12"] >= 2),
        both=count(lambda r: bool(r["features"]) and r["prose"]["12"] >= 2),
        conservativeBoth=count(lambda r: bool({"grid", "record"} & set(r["features"])) and r["prose"]["12"] >= 2),
        mixedUntaggedProse=count(lambda r: bool(r["features"]) and r["outsideAnyHeader"] >= 2),
        embeddedText=count(lambda r: r["insideCellsOrValues"] >= 2),
        richWithoutProse=count(lambda r: bool(r["features"]) and r["prose"]["12"] < 2),
        proseWithoutRich=count(lambda r: not r["features"] and r["prose"]["12"] >= 2),
        neither=count(lambda r: not r["features"] and r["prose"]["12"] < 2),
    )
    metrics["jointSensitivity"] = {
        f"{n}units{k}regions": sum(bool(r["features"]) and r["prose"][str(n)] >= k for r in files)
        for n, k in [(8, 2), (12, 1), (12, 2), (24, 2)]
    }
    metrics["structurePerFile"] = {
        kind: sum(kind in r["features"] for r in files) for kind in ["grid", "record", "labeledFields", "headings"]
    }
    return metrics


def run():
    stats = {}
    for pf in ["product_manager", "backend_developer"]:
        d = ROOT / pf / "intake"
        manifest = json.loads((d / "complete.json").read_bytes())
        files = [classify(json.loads(gzip.decompress((d / f["filename"]).read_bytes()))) for f in manifest["files"]]
        stats[pf] = dict(files=files, metrics=summarize(files))
    allfiles = [r for p in stats.values() for r in p["files"]]
    byformat = defaultdict(list)
    for r in allfiles:
        byformat[r["format"]].append(r)
    result = dict(
        primaryRule=(
            "At least two distinct ordinary body lines/paragraphs with sentence-ending punctuation and "
            "at least 12 word-equivalents each, together with either a 2x2 source grid, JSON object with "
            "3 distinct named fields, 3 explicit key/value text lines, or 2 explicit headings. A labeled "
            "cell/value never counts as separate ordinary body. Word-equivalents are Latin alphanumeric "
            "words plus half the Han-glyph count. Section-bearing paragraphs count as body; a separate "
            "measurement requires no heading context."
        ),
        panels=stats,
        all=summarize(allfiles),
        formats={k: summarize(v) for k, v in sorted(byformat.items())},
    )
    (ROOT / "intake-profile.json").write_bytes(wire(result))
    print(json.dumps({k: v["metrics"] for k, v in stats.items()}, indent=1))
    print(json.dumps(result["all"]))
    for k, v in result["formats"].items():
        print(k, v["files"], v["surface"], v["prose"], v["both"])


if __name__ == "__main__":
    run()
