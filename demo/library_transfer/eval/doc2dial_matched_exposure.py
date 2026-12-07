"""Match actual paired opening lengths by retaining the longest verified source prefix within the shorter response."""

import gzip
import json
from collections import defaultdict
from statistics import mean

from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import doc2dial_sections, study
from demo.library_transfer.hierarchy.reader import Source, Span
from demo.library_transfer.reader.engine import tokens


def clip(opening, docs, budget):
    kept = []
    text = ""
    for name, lo, hi in opening["ranges"]:
        source = docs[name]
        prefix = text + ("\n\n" if text else "")

        full = prefix + source.card(Span(name, lo, hi))
        if tokens(full) <= budget:
            text = full
            kept.append([name, lo, hi])
            continue
        # Exact scan for this final shortened fragment. Tokenization can merge at the end of the prefix.
        for end in range(hi - 1, lo, -1):
            short = prefix + source.card(Span(name, lo, end))
            if tokens(short) <= budget:
                kept.append([name, lo, end])
                text = short
                break
        break
    used = tokens(text)
    assert used <= budget
    if opening["tokens"] <= budget:
        assert kept == opening["ranges"] and used == opening["tokens"]
    return kept, used


def exposure(target, ranges):
    shown = [(a, b) for k, a, b in ranges if k == target["document"]]
    return doc2dial_sections.contains(target["solution"], shown)


def run():
    rows = []
    for label, src in trial.SOURCES.items():
        for p in "AB":
            d = src / p
            originals = json.loads(gzip.decompress((d / "openings.json.gz").read_bytes()))
            short = study.read(d / "short-controls.json")["rows"]
            packets = {(r["id"], r["scope"], r["arm"]): r for r in [*originals, *short] if r["cap"] == 300}
            docs = {name: Source(name, (d / "corpus" / name).read_text()) for name in study.read(d / "files.json")}
            for proof in study.read(d / "proof.json"):
                qid = proof["id"]
                for scope in ("library", "file"):
                    candidate = packets[qid, scope, "wholeSection"]
                    for arm in trial.ARMS[:-1]:
                        other = packets[qid, scope, arm]
                        cap = min(candidate["tokens"], other["tokens"])
                        c, nc = clip(candidate, docs, cap)
                        b, nb = clip(other, docs, cap)
                        rows.append(
                            dict(
                                study=label,
                                panel=p,
                                id=qid,
                                scope=scope,
                                baseline=arm,
                                pairedCap=cap,
                                baselineUsed=nb,
                                sectionsUsed=nc,
                                baselineComplete=exposure(proof, b),
                                sectionsComplete=exposure(proof, c),
                                baselineOriginalComplete=exposure(proof, other["ranges"]),
                                sectionsOriginalComplete=exposure(proof, candidate["ranges"]),
                                baselineRanges=b,
                                sectionRanges=c,
                            )
                        )
    groups = defaultdict(list)
    for r in rows:
        for label in (r["study"], r["study"] + "-" + r["panel"], "all"):
            groups[label, r["scope"], r["baseline"]].append(r)
    summary = [
        dict(
            cohort=s,
            scope=scope,
            baseline=b,
            n=len(group),
            meanPairedCap=mean(r["pairedCap"] for r in group),
            meanBaseline=mean(r["baselineUsed"] for r in group),
            meanSections=mean(r["sectionsUsed"] for r in group),
            unequalActual=sum(r["sectionsUsed"] != r["baselineUsed"] for r in group),
            withinTwoTokens=sum(abs(r["sectionsUsed"] - r["baselineUsed"]) <= 2 for r in group),
            baselineComplete=sum(r["baselineComplete"] for r in group),
            sectionsComplete=sum(r["sectionsComplete"] for r in group),
            baselineOriginalComplete=sum(r["baselineOriginalComplete"] for r in group),
            sectionsOriginalComplete=sum(r["sectionsOriginalComplete"] for r in group),
        )
        for (s, scope, b), group in sorted(groups.items())
    ]
    study.write_once(
        study.root_for("doc2dial-neighbor-transfer") / "actual-length-matched-source.json",
        dict(
            method="Secondary source-only sensitivity. Retain the original sequence of ranges and text. "
            "Clip each pair to the shorter original actual rendered response, recomputing the line/URL citation "
            "of a shortened final range. The title can prevent the last partial range from fitting. All output "
            "is original verified text; the evidence and answer do not enter clipping. No models rerun here.",
            freezes={k: study.filehash(v / "freeze.json") for k, v in trial.STAGES.items()},
            summary=summary,
            rows=rows,
        ),
    )
    for r in summary:
        if r["cohort"] in ("original", "new", "all") and r["scope"] == "library":
            print(
                r["cohort"],
                r["baseline"],
                r["baselineComplete"],
                r["sectionsComplete"],
                r["withinTwoTokens"],
                flush=True,
            )


if __name__ == "__main__":
    run()
