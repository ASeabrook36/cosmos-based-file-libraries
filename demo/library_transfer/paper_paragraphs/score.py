"""Check marked passages and the publisher's actual extractive answer strings independently."""

import argparse
import gzip
import json
import re
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.numbered_prose.score import cluster, merged
from demo.library_transfer.paper_replication import selection as papers
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from . import prepare, retrieve

DEV = study.root_for("paragraph-transfer")
OUT = prepare.OUT / "source-evaluation"
METRICS = ("highlight", "literal", "literalMulti", "literalLocatable", "shortHighlights")


def locations(text, term):
    words = term.split()
    if not words:
        return []
    pattern = r"\s+".join(re.escape(w) for w in words)
    if re.match(r"\w", words[0][0]):
        pattern = r"(?<!\w)" + pattern
    if re.match(r"\w", words[-1][-1]):
        pattern += r"(?!\w)"
    return [m.span() for m in re.finditer(pattern, text)]


def witness(data, source):
    lines = source.text.splitlines()
    points = source.lines
    highlights, short, exact, lengthy = [], [], [], []
    for a in data:
        if not a["target"]:
            continue
        if a["eligible"]["highlights"]:
            whole = []
            strict = []
            for options in a["chains"]:
                spans = []
                small = []
                for chain in options:
                    group = [(points[n - 1] + i, points[n - 1] + j) for n, i, j in chain]
                    assert all(i < j for i, j in group)
                    spans.append(group)
                    if all(2 * (j - i) <= max(1, len(lines[n - 1].strip())) for n, i, j in chain):
                        small.append(group)
                assert spans
                whole.append(spans)
                strict.append(small)
            highlights.append(whole)
            if all(strict):
                short.append(strict)
        phrases = list(dict.fromkeys(s for s in a["extractive"] if s.strip()))
        if not phrases:
            continue
        one_answer = [[[*pos] for pos in locations(source.text, term)] for term in phrases]
        # Each literal must be covered completely, but distinct answer components may occur in different excerpts.
        chains = [[[pos] for pos in opts] for opts in one_answer]
        exact.append(chains)
        if sum(len(re.findall(r"\w+", v)) for v in phrases) >= 2:
            lengthy.append(chains)
    return dict(
        highlight=highlights,
        literal=exact,
        literalMulti=lengthy,
        literalLocatable=[a for a in exact if all(a)],
        shortHighlights=short,
    )


def complete(alternatives, shown):
    if not alternatives:
        return None
    return any(
        all(any(all(any(lo <= a and b <= hi for lo, hi in shown) for a, b in chain) for chain in opts) for opts in ann)
        for ann in alternatives
    )


def assess(source, name, ann, rr, qid):
    proof = witness(ann, source)
    r = next(v for v in rr["rows"] if v["id"] == qid)
    cap = Packet(source, name, 900)
    views = {}
    for arm in retrieve.ARMS:
        v = r["views"][arm + "/900"]
        text = "\n\n".join(cap.card(a, b) for a, b in v["ranges"])
        assert tokens(text) == v["tokens"] <= 900 and study.qc.digest(text.encode()) == v["sha256"]
        showing = merged(v["ranges"], source.text)
        views[arm] = {**{k: complete(opts, showing) for k, opts in proof.items()}, "tokens": v["tokens"], "ms": v["ms"]}
    return views


def development():
    cache = prepare.read("train")
    rows = []
    for file in study.read(DEV / "neutral.json"):
        if file["family"] != "qasper":
            continue
        pub = cache[file["upstream"].split("/", 1)[1]]
        root = DEV / file["panel"] / "qasper"
        name = file["document"]
        blob = root / (name + ".json.gz")
        assert study.filehash(blob) == study.read(root / "sources-lock.json")["files"][blob.name]
        rr = json.loads(gzip.decompress(blob.read_bytes()))
        source = Source((DEV / "corpus" / name).read_bytes().decode())
        for q in file["questions"]:
            real = next(v for v in pub["qas"] if v["question_id"] == q["id"])
            lines, annotations, _ = papers.annotate(pub, real)
            assert "\n".join(lines) == source.text and rr["source"] == file["sha256"]
            ann = [
                {**a, "extractive": raw["answer"]["extractive_spans"]}
                for a, raw in zip(annotations, real["answers"], strict=True)
            ]
            rows.append(
                dict(id=q["id"], document=name, panel=file["panel"], views=assess(source, name, ann, rr, q["id"]))
            )
    assert len(rows) == 84
    return rows


def independent(panel):
    root = prepare.OUT / panel
    files = study.read(root / "retrieval-lock.json")["files"]
    refs = study.read(root / "evaluator/reference.json")
    rows = []
    for q in study.read(root / "neutral.json"):
        uid = q["id"]
        name = q["document"]
        p = root / "openings" / (uid + ".json.gz")
        assert study.filehash(p) == files[uid]
        rr = json.loads(gzip.decompress(p.read_bytes()))
        assert rr["source"] == q["sha256"] == study.filehash(root / "corpus" / name)
        src = Source((root / "corpus" / name).read_bytes().decode())
        rows.append(
            dict(
                id=uid,
                document=name,
                panel=panel,
                status=refs[uid]["status"],
                views=assess(src, name, refs[uid]["annotations"], rr, uid),
            )
        )
    assert len(rows) == 32
    return rows


def freeze():
    OUT.mkdir(exist_ok=True)
    study.write_once(
        OUT / "plan-v2.json",
        dict(
            source=study.filehash(prepare.OUT / "selection-lock.json"),
            code=study.filehash(Path(__file__)),
            method="Case-sensitive literal publisher extractive spans with whitespace "
            "flexibility and complete alphanumeric word boundaries at their original positions. All components of any "
            "one annotator's answer must be present. Multiword sensitivity requires at least two lexical words across "
            "an annotation's answer. A short-highlight proof requires one complete annotated variant in which every "
            "highlight component occupies at most half its source line. Includes only independent observed source; "
            "equivalent alternate prose remains available to blind answer judges.",
        ),
    )


def summarize(tag, rows):
    summary = {}
    paired = {}
    for name, rs in (("pooled", rows), *((panel, [r for r in rows if r["panel"] == panel]) for panel in "AB")):
        if not rs:
            continue
        for arm in retrieve.ARMS:
            visible = [v["views"][arm] for v in rs]
            summary[name + "/" + arm] = {
                "n": len(rs),
                "meanTokens": round(mean(v["tokens"] for v in visible), 2),
                "medianLocalMs": round(median(v["ms"] for v in visible), 2),
                **{
                    k: dict(
                        positive=sum(v[k] for v in visible if v[k] is not None),
                        eligible=sum(v[k] is not None for v in visible),
                    )
                    for k in METRICS
                },
            }
            if arm == "paragraph":
                continue
            for k in METRICS:
                ds = [
                    (r, int(r["views"]["paragraph"][k]) - int(r["views"][arm][k]))
                    for r in rs
                    if r["views"][arm][k] is not None
                ]
                if ds:
                    paired[name + "/" + arm + "/" + k] = dict(
                        wins=sum(d > 0 for _, d in ds),
                        losses=sum(d < 0 for _, d in ds),
                        evaluatedQuestions=len(ds),
                        changePP=round(100 * mean(d for _, d in ds), 2),
                        **cluster(ds, "document"),
                    )
    study.write_once(OUT / (tag + ".json"), dict(metrics=summary, comparisons=paired, rows=rows))
    md = [
        "# Publisher evidence and extractive-answer checks on " + tag,
        "QASPER researchers select whole paragraphs for evidence. Optional shorter highlights can still be long. "
        "Every source packet uses 900 rendered tokens or fewer. A literal answer check accepts every component "
        "of any one originally extractive answer anywhere in the visible text. This check can miss paraphrases "
        "and can count a string used in the wrong context.",
        table(
            [
                "Reader",
                "Complete highlight",
                "Half-paragraph highlight subset",
                "Literal answer",
                "Multiple-word literal",
                "Full-file locatable literals",
                "Mean source tokens",
                "Median local ms",
            ],
            [
                [
                    arm,
                    *[
                        str(s[k]["positive"]) + "/" + str(s[k]["eligible"])
                        for k in ("highlight", "shortHighlights", "literal", "literalMulti", "literalLocatable")
                    ],
                    s["meanTokens"],
                    s["medianLocalMs"],
                ]
                for arm in retrieve.ARMS
                for s in [summary["pooled/" + arm]]
            ],
        ),
        table(
            ["Paragraph against", "Endpoint", "Wins", "Losses", "Paired difference pp", "95% document interval"],
            [
                [arm, k, z["wins"], z["losses"], z["changePP"], z["pooled95PP"]]
                for arm in ("shifted", "flat425", "near425", "flat190")
                for k in ("highlight", "literal", "literalMulti", "shortHighlights")
                if (z := paired.get("pooled/" + arm + "/" + k))
            ],
        ),
    ]
    (OUT / (tag + ".md")).write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("development", "A", "B", "pooled", "plan"))
    panel = cli.parse_args().panel
    freeze()
    if panel == "development":
        summarize(panel, development())
    elif panel == "pooled":
        summarize(panel, independent("A") + independent("B"))
    elif panel in ("A", "B"):
        summarize(panel, independent(panel))
