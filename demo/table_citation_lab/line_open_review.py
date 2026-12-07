"""Replay the same ordinary-line answers with or without a source-verified on-click header."""

import argparse
import gzip
import json
import sys
import time
from collections import defaultdict

import review
import trial

from demo.frozen_transfer import grade as common
from demo.row_header_trial import grade as engine
from fli_demo.table_line_open import TableLineOpener


def datasets(series):
    if series == "prior":
        base = trial.previous.RECORD
        packets = {(p["id"], p["arm"]): p for p in trial.read(base / "packets.json")}
        for tier in trial.MODELS:
            for row in trial.read(base / tier / "answers.json"):
                if row["arm"] == "current":
                    p = packets[row["id"], "current"]
                    yield tier, row["id"], row["answer"], [p]
    else:
        for tier in trial.MODELS:
            rows = json.loads(gzip.decompress((trial.OUT / tier / "traces.json.gz").read_bytes()))
            for r in rows:
                if r["arm"] == "current":
                    yield tier, r["id"], r["answer"], r["searches"]


def build(series):
    fixture = (trial.previous.HERE if series == "prior" else trial.HERE) / "fixture"
    gold = {q["id"]: (q, p.parent) for p in fixture.glob("*/gold.json") for q in trial.read(p)}
    readers = {p: TableLineOpener(p / "originals", p.name) for _, p in gold.values()}
    cases, groups, lookup, diagnostic = {}, defaultdict(set), {}, []
    for tier, qid, answer, searches in datasets(series):
        q, path = gold[qid]
        reader = readers[path]
        delivered = {}
        exact = []
        for packet in searches:
            for s in packet["sources"]:
                k = (s["document"], s["start_line"], s["end_line"])
                owner = reader.context.owners[k[:2]]
                original = owner.evidence(k[1], k[2])
                assert all(
                    s[field] == original[field]
                    for field in ("document", "start_line", "end_line", "heading_path", "text")
                )
                exact.append(original)
                delivered[k] = dict(
                    document=k[0],
                    section=s["heading_path"],
                    lines="\n".join(f"L{n} {v}" for n, v in enumerate(s["text"].splitlines(), k[1])),
                )
        start = time.perf_counter_ns()
        binding = reader.bind(answer, exact)
        chunks = []
        last = 0
        openings = []
        for lnk in binding["links"]:
            result = reader.open(lnk["target"])
            h = result["header"]
            # Use only the visible supporting header coordinate. The candidate's wording remains unchanged.
            chunks.append(answer[last : lnk["end"]] + " [column headers: " + h["citation"] + "]")
            last = lnk["end"]
            openings.append([lnk["reference"], h["citation"]])
        chunks.append(answer[last:])
        elapsed = (time.perf_counter_ns() - start) / 1e6
        normalized = "".join(chunks)
        diagnostic.append(dict(tier=tier, id=qid, family=path.name, localMs=elapsed, openings=openings))
        for arm, candidate in (("literal", answer), ("with_headers", normalized)):
            payload = dict(
                question=q["question"],
                referenceAnswer=q["answer"],
                facts=[f["text"] for f in q["facts"]],
                delivered=list(delivered.values()),
                candidateAnswer=candidate,
            )
            if series == "prior":
                payload["additionalDeliveredMetadata"] = searches[0]["metadata"]
            uid = common.idhash(payload)[:16]
            cases[uid] = dict(caseId=uid, **payload)
            groups[qid].add(uid)
            lookup[tier, qid, arm] = (uid, [], [])
    return cases, groups, lookup, diagnostic


def main():
    cli = argparse.ArgumentParser(add_help=False)
    cli.add_argument("--series", choices=("prior", "fresh"), required=True)
    args, other = cli.parse_known_args()
    out = trial.OUT / "line-open" / args.series
    out.mkdir(parents=True, exist_ok=True)
    cases, groups, lookup, diagnostic = build(args.series)
    if "--run" in other:
        trial.save(out / "openings.json", diagnostic)
    engine.load_cases = lambda: (cases, groups, lookup)
    engine.RULES = review.RULES
    engine.RECORD = out
    engine.run_answers.ARMS = ("literal", "with_headers")
    sys.argv = [sys.argv[0], *other, "--work", str(trial.WORK / ("line-open-" + args.series))]
    engine.main()


if __name__ == "__main__":
    main()
