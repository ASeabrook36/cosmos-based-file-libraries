"""Decompose scored differences into changes to original content and attached context after the primary analysis."""

import gzip
import json
import re
from collections import Counter, defaultdict

from demo.library_transfer.claim_evidence import score_packets as trial
from demo.library_transfer.claim_evidence import scoring
from demo.library_transfer.eval import study

SUFFIX = re.compile(r"_(?:header_cell|cell|sentence|item|table_caption|section|title)(?:_\d+)*$")


def relation_changes(candidate, control):
    gain = candidate["withContextComplete"]
    other = control if gain else candidate
    matching = [s for s in other["alternatives"] if s["contentComplete"]]
    if not matching:
        return "missing-content", []
    contexts = [dict(index=a["index"], missing=a["missingContext"]) for a in matching]
    family = " OR ".join(sorted({"+".join(sorted({scoring.context_type(x) for x in s["missing"]})) for s in contexts}))
    return family, contexts


def run():
    counts = []
    missing = defaultdict(set)
    gross = []
    claims = {}
    for panel in "AB":
        for r in study.read(trial.ROOT / panel / "eval" / "claims.json"):
            claims[r["id"]] = r
    for cap in (900, 160):
        rows = trial.read_gz(trial.OUT / f"scored-{cap}.json.gz")
        by = {(r["id"], r["method"]): r for r in rows if r["cohort"] == "natural"}
        bins = defaultdict(Counter)
        for (i, a), rec in by.items():
            if a != "governing":
                continue
            c = rec["assessment"]
            for alt in c["alternatives"]:
                missing[rec["panel"], i].update(alt["absentFromCorpus"])
            for arm in sorted(trial.ARMS - {"governing"}):
                baseline = by[i, arm]["assessment"]
                if c["withContextComplete"] == baseline["withContextComplete"]:
                    continue
                kind, alternatives = relation_changes(c, baseline)
                advantage = "candidateGain" if c["withContextComplete"] else "candidateLoss"
                bins[arm, advantage][kind] += 1
                gross.append(
                    dict(
                        id=i,
                        cap=cap,
                        panel=rec["panel"],
                        control=arm,
                        change=advantage,
                        missingCategory=kind,
                        otherwiseCompleteAlternatives=alternatives,
                        claim=claims[i]["claim"],
                        nativeLabel=claims[i]["label"],
                    )
                )
        counts.extend(dict(cap=cap, control=k[0], change=k[1], causes=dict(v)) for k, v in sorted(bins.items()))
    direct = []
    for (p, i), ids in missing.items():
        if not ids:
            continue
        base = trial.ROOT / p
        library = {trial.nfc(s["title"]): s for s in study.read(base / "library.json")}
        for ident in sorted(ids):
            match = SUFFIX.search(ident)
            src, local = ident[: match.start()], ident[match.start() + 1 :]
            doc = library[src]
            original = json.loads(gzip.decompress((base / "sources" / (doc["sha256"] + ".json.gz")).read_bytes()))
            candidates = [
                c["value"]
                for key in original["order"]
                if key.startswith("table_")
                for row in original[key]["table"]
                for c in row
                if c["id"] == local
            ]
            direct.append(
                dict(
                    id=i,
                    panel=p,
                    identifier=ident,
                    sourceSHA256=doc["sha256"],
                    exactSourceValues=candidates,
                    physicallyEmptyCell=bool(candidates) and all(not v.strip() for v in candidates),
                )
            )
    study.write_once(
        trial.OUT / "source-diagnosis.json",
        dict(
            sourceResultsSHA256=study.filehash(trial.OUT / "source-results.json"),
            summary=counts,
            allStrictChanges=gross,
            unavailableOriginalClaims=len({r["id"] for r in direct}),
            directInspection=direct,
        ),
    )


if __name__ == "__main__":
    run()
