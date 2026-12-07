"""Seal, retrieve and grade linked editorial sources in the entire original Django manual."""

import argparse
import hashlib
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine

from .reader import ReferenceReader, contains, has_role, visible_ranges
from .rst import Manual, substantive

ROOT = Path("/local/Projects/subq-benchmarks/corpora_cache/django/docs")
OUT = study.RECORDS / "django-editorial-links"
ARMS = ("flat", "nearby", "raw425", "raw425_neighbor", "raw_multiscale", "seed_raw", "seed_near", "seed_links")


def cohort(manual):
    neutral = []
    evaluator = {}
    for doc, heads in manual.heads.items():
        if not doc.startswith("faq/") or doc == "faq/index.txt":
            continue
        ls = manual.lines[doc]
        for k, (n, text) in enumerate(heads):
            if not text.endswith("?"):
                continue
            last = next((j - 1 for j, _ in heads[k + 1 :] if ls[j].strip()[0] == ls[n].strip()[0]), len(ls))
            body = " ".join(
                line.strip() for line in ls[n + 1 : last] if line.strip() and not line.lstrip().startswith(".. _")
            )
            edges = [e for e in manual.edges[doc] if n < e.start <= e.end <= last]
            dest = {(e.target, e.first, e.last) for e in edges}
            q = "Q" + hashlib.sha256((doc + "\n" + str(n) + "\n" + text).encode()).hexdigest()[:12]
            neutral.append({"id": q, "question": text})
            evaluator[q] = {
                "doc": doc,
                "line": n,
                "last": last,
                "edges": edges,
                "redirect": len(dest) == 1
                and len(body.split()) <= 50
                and any(word in body.lower() for word in ("see", "guide", "document", "instructions")),
            }
    return neutral, evaluator


def design(manual):
    here = Path(__file__).resolve().parent
    files = [here / "study.py", here / "reader.py", here / "rst.py", here / "protocol.md"]
    files.extend(p for module in ("reader", "raw_controls") for p in (study.TRIAL / module).glob("*.py"))
    neutral, _ = cohort(manual)
    d = {
        "code": {str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
        "corpus": {
            "project": "Django",
            "commit": "5b0c26e7f6165433e212b27939e6e7940e0eb471",
            "sourceFileSHA256": {doc: study.filehash(ROOT / doc) for doc in manual.lines},
            "files": len(manual.lines),
        },
        "neutralQuestions": len(neutral),
        "arms": list(ARMS),
        "maxTokens": 900,
        "identicalSeedTokensCap": 350,
    }
    study.write_once(OUT / "neutral.json", neutral)
    study.write_once(OUT / "design.json", d)
    return neutral


def retrieve(manual):
    design(manual)
    qs = study.read(OUT / "neutral.json")
    assert all(set(q) == {"id", "question"} for q in qs)
    rows = []
    timing = []
    with DenseEncoder("/private/tmp/fli-django-rst-frozen.sqlite") as enc:
        e = Engine(ROOT, enc)
        raw = RawReader(e)
        reader = ReferenceReader(e, raw, manual)
        try:
            originals = {d: (e.digests[d], e.lines[d]) for d in e.lines}
            rng = random.Random(6172026)
            rng.shuffle(qs)
            for i, q in enumerate(qs):
                arms = {}
                activated = []
                order = ARMS[i % len(ARMS) :] + ARMS[: i % len(ARMS)]
                for arm in order if i % 2 == 0 else order[::-1]:
                    if arm in ("flat", "nearby"):
                        v = e.packet(q["question"], arm)
                        ms = v["retrievalMs"]
                    elif arm.startswith("raw"):
                        v = raw.packet(q["question"], arm)
                        ms = v["retrievalMs"]
                    else:
                        v, links, ms = reader.packet(q["question"], arm)
                        if arm == "seed_links":
                            activated = links
                    study.check_sources(v, originals, 900)
                    arms[arm] = {k: v[k] for k in ("text", "tokens", "sources")}
                    timing.append({"id": q["id"], "arm": arm, "ms": ms})
                rows.append({**q, "arms": arms, "activated": activated})
        finally:
            raw.close()
            e.close()
    study.write_once(OUT / "packets.json", rows)
    if not (OUT / "times.json").exists():
        study.write_once(OUT / "times.json", timing)
    study.write_once(
        OUT / "freeze.json",
        {
            "designSHA256": study.filehash(OUT / "design.json"),
            "packetsSHA256": study.filehash(OUT / "packets.json"),
            "neutralSHA256": study.filehash(OUT / "neutral.json"),
        },
    )


def score(manual):
    design(manual)
    frozen = study.read(OUT / "freeze.json")
    assert frozen["packetsSHA256"] == study.filehash(OUT / "packets.json")
    _, gold = cohort(manual)
    rows = []
    timing = {(r["id"], r["arm"]): r["ms"] for r in study.read(OUT / "times.json")}
    for q in study.read(OUT / "packets.json"):
        ref = gold[q["id"]]
        for arm, view in q["arms"].items():
            ranges = visible_ranges(view)
            matches = defaultdict(list)
            for edge in ref["edges"]:
                pointer = has_role(manual, ranges, edge)
                target = any(
                    s["document"] == edge.target
                    and edge.first <= s["start_line"] <= edge.last
                    and substantive(s["text"])
                    for s in view["sources"]
                )
                lead = any(
                    contains(ranges, (edge.target, n), 0, len(manual.lines[edge.target][n - 1])) for n in edge.lead
                )
                matches[edge.target, edge.first, edge.last].append((pointer and target, pointer and lead))
            visible = any(
                s["document"] == ref["doc"] and ref["line"] <= s["start_line"] <= ref["last"] for s in view["sources"]
            )
            matches = [(any(x[0] for x in vs), any(x[1] for x in vs)) for vs in matches.values()]
            rows.append(
                {
                    "id": q["id"],
                    "question": q["question"],
                    "file": ref["doc"],
                    "arm": arm,
                    "tokens": view["tokens"],
                    "lookupMs": timing[q["id"], arm],
                    "linkedQuestion": bool(matches),
                    "origin": visible,
                    "redirect": ref["redirect"],
                    "anyDestinationWithPointer": any(x[0] for x in matches),
                    "anyLeadWithPointer": any(x[1] for x in matches),
                    "allLeadsWithPointers": bool(matches) and all(x[1] for x in matches),
                    "activated": len(q["activated"]) if arm == "seed_links" else 0,
                }
            )
    summary = {}
    for grp in ("all", "linked", "unlinked", "redirect"):
        for arm in ARMS:
            vs = [
                r
                for r in rows
                if r["arm"] == arm
                and {
                    "all": True,
                    "linked": r["linkedQuestion"],
                    "unlinked": not r["linkedQuestion"],
                    "redirect": r["redirect"],
                }[grp]
            ]
            summary[grp + "/" + arm] = {
                "n": len(vs),
                "meanSourceTokens": round(mean(r["tokens"] for r in vs), 1) if vs else None,
                "medianLookupMs": round(median(r["lookupMs"] for r in vs), 2) if vs else None,
                **{
                    k: sum(bool(r[k]) for r in vs)
                    for k in (
                        "origin",
                        "anyDestinationWithPointer",
                        "anyLeadWithPointer",
                        "allLeadsWithPointers",
                        "activated",
                    )
                },
            }
    paired = {}
    for grp in ("linked", "redirect"):
        eligible = {r["id"] for r in rows if (r["linkedQuestion"] if grp == "linked" else r["redirect"])}
        table = {(r["id"], r["arm"]): r for r in rows}
        for a in ARMS[:-1]:
            comparisons = [
                (table[q, "seed_links"]["anyLeadWithPointer"], table[q, a]["anyLeadWithPointer"]) for q in eligible
            ]
            paired[grp + "/" + a] = {
                "wins": sum(x and not y for x, y in comparisons),
                "losses": sum(y and not x for x, y in comparisons),
            }
    data = {
        "summary": summary,
        "paired": paired,
        "rows": rows,
        "digest": study.filehash(OUT / "freeze.json"),
        "parsedOriginalEdges": sum(len(x) for x in manual.edges.values()),
        "sourceWords": sum(len(x.split()) for ls in manual.lines.values() for x in ls),
        "sourceMaterials": (
            "The reader gets only the natural FAQ heading. The measured task is reaching the editor's source and its "
            "linked destination. Answer quality and the necessity of each link require separate validation."
        ),
    }
    study.write_once(OUT / "comparison.json", data)
    print({k: v for k, v in summary.items() if k.startswith("linked/") or k == "redirect/seed_links"}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("seal", "run", "score"))
    action = p.parse_args().action
    manual = Manual(ROOT)
    if action == "seal":
        design(manual)
        print("Frozen", study.filehash(OUT / "design.json"), flush=True)
    elif action == "run":
        retrieve(manual)
        score(manual)
    else:
        score(manual)
