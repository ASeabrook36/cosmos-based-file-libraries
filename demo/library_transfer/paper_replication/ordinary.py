"""Score the earlier high-quality ordinary neighboring readers alongside each real paper section index."""

import argparse
import gzip
import json
from statistics import mean, median

from demo.library_transfer.eval.study import check_sources
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.expanded_report import check_highlight
from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.score import ranges
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.paper_tree.score import interval
from demo.library_transfer.raw_controls.engine import RawReader
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.scoped.reader import DocumentEngine

from .selection import HERE, OUT

ARMS = ("flat", "nearby", "raw425_neighbor")


def seal():
    save(
        OUT / "ordinary-control-lock.json",
        dict(
            primary=sha(OUT / "retrieval-lock.json"),
            implementation=sha(HERE / "ordinary.py"),
            arms=ARMS,
            budgets=[900, 5500],
            rule=("Use the original 190-token flat and nearby readers and the 425-token reader with the best neighbor. "
                  "All receive the same file and human source key. No answer calls."),
        ),
    )


def run(label):
    seal()
    inputs = OUT / "inputs" / label
    dest = OUT / "ordinary" / label
    dest.mkdir(parents=True, exist_ok=True)
    qs = json.loads((inputs / "selection.json").read_text())
    gd = json.loads((inputs / "crossline-source-key.json").read_text())
    result = []
    with DenseEncoder(CACHE) as enc:
        for i, q in enumerate(qs):
            uid = q["id"]
            doc = q["paper"] + ".md"
            f = inputs / "corpus" / doc
            target = dest / (uid + ".json.gz")
            if not target.exists():
                e = DocumentEngine(inputs / "corpus", enc, doc)
                raw = RawReader(e)
                views = {}
                for cap in (900, 5500):
                    for a in ARMS:
                        views[f"{a}/{cap}"] = (
                            raw.packet(q["question"], a, cap)
                            if a == "raw425_neighbor"
                            else e.packet(q["question"], a, cap)
                        )
                raw.close()
                e.close()
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(gzip.compress(json.dumps(views, separators=(",", ":")).encode(), mtime=0))
                tmp.rename(target)
            views = json.loads(gzip.decompress(target.read_bytes()))
            lines = f.read_text().splitlines()
            original = {doc: (sha(f), lines)}
            vals = {}
            for k, v in views.items():
                cap = int(k.split("/")[1])
                check_sources(v, original, cap)
                vals[k] = dict(
                    highlights=check_highlight(gd[uid], ranges(v, lines)), tokens=v["tokens"], ms=v["retrievalMs"]
                )
            result.append(dict(id=uid, views=vals))
            if not (i + 1) % 9:
                print(label, i + 1, "ordinary controls", flush=True)
    save(OUT / "ordinary" / (label + "-results.json"), result)


def report():
    groups = {}
    for label in ("A", "B"):
        p = OUT / "ordinary" / (label + "-results.json")
        s = OUT / "results" / label / "source-scores.json"
        if p.exists() and s.exists():
            ref = {r["id"]: r["results"] for r in json.loads(s.read_text())}
            groups[label] = [(r["views"], ref[r["id"]]) for r in json.loads(p.read_text())]
    if len(groups) == 2:
        groups["both"] = groups["A"] + groups["B"]
    select = []
    for label, rs in groups.items():
        for cap in (900, 5500):
            for a in ("authorSection", "authorAllLevels", "wholeAuthorSection"):
                for b in ARMS:
                    ours = [x[f"{a}/{cap}"] for _, x in rs]
                    base = [x[f"{b}/{cap}"] for x, _ in rs]
                    d = [int(z["highlights"]) - int(y["highlights"]) for z, y in zip(ours, base, strict=True)]
                    select.append(
                        dict(
                            panel=label,
                            cap=cap,
                            arm=a,
                            control=b,
                            n=len(d),
                            proof=sum(z["highlights"] for z in ours),
                            ordinary=sum(y["highlights"] for y in base),
                            gains=d.count(1),
                            losses=d.count(-1),
                            points=round(100 * mean(d), 2),
                            interval=interval(d),
                            meanOrdinaryTokens=round(mean(y["tokens"] for y in base)),
                            medianOrdinaryMS=round(median(y["ms"] for y in base), 2),
                        )
                    )
    if select:
        save(OUT / "ordinary" / ("paired-" + "-".join(k for k in groups if k != "both") + ".json"), select)
        text = table(
            [
                "Panel",
                "Cap",
                "Reader / ordinary",
                "Proofs / N",
                "Gain / loss",
                "Net pp [95% paper bootstrap]",
                "Ordinary tokens",
                "Ordinary ms",
            ],
            [
                [
                    r["panel"],
                    r["cap"],
                    r["arm"] + " / " + r["control"],
                    f"{r['proof']} vs {r['ordinary']} / {r['n']}",
                    f"{r['gains']} / {r['losses']}",
                    f"{r['points']} {r['interval']}",
                    r["meanOrdinaryTokens"],
                    r["medianOrdinaryMS"],
                ]
                for r in select
            ],
        )
        (OUT / "ordinary" / "readout.md").write_text(
            "# Complete paper evidence versus established passage and neighbor readers\n\n" + text + "\n"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("A", "B", "seal", "report"))
    a = p.parse_args()
    if a.action == "seal":
        seal()
    elif a.action == "report":
        report()
    else:
        run(a.action)
        report()
