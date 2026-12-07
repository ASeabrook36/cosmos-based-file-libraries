"""Exploratory coverage of frozen opening evidence, independent of native answer grading."""

import json
from collections import defaultdict
from statistics import mean

from .census import BASE, OUT, read, save, sha
from .coverage import GEOMETRY_SEAL, ProofCoverage
from .join import comparisons


def planned():
    registry = {}
    for z in comparisons():
        p = z["panel"]
        if not p.startswith(("Scan-", "Longform-", "MTRAG-")):
            for stage in (z["stage"], z["baselineStage"]):
                name = "packets.json" if stage == "primary" else stage + "/packets.json"
                registry[p, name] = None
    aliases = dict(primary="Primary", unscoped="Authored-unscoped", u1="U1", u2="U2")
    aliases["scope-c"] = "Published-C"
    for tag, p in aliases.items():
        registry[p, f"pool-{tag}-views.json"] = [
            "standardHybridFlat",
            "standardHybridNear",
            "documentHybridFlat",
            "documentHybridNear",
        ]
        registry[p, f"prefix-{tag}-views.json"] = ["flat", "nearby", "ctxFlat", "ctxNearby", "ctxOriginal"]
    for tag, p in (("primary", "Primary"), ("unscoped", "Authored-unscoped")):
        registry[p, f"menu-{tag}/rank-control-packets.json"] = None
    return registry


def run():
    evaluators = {}
    g = {(r["panel"], r["id"]): r["geometry"] for r in read(OUT / "rows.json")}
    packet_files = {}
    counts = []
    decisions = []
    for (p, f), arms in planned().items():
        path = BASE / f
        if not path.is_file():
            packet_files[f] = dict(status="missing")
            continue
        if p not in evaluators:
            evaluators[p] = ProofCoverage(p)
        evaluator = evaluators[p]
        qrows = read(path)
        if {q["id"] for q in qrows} != evaluator.questions:
            packet_files[f] = dict(
                status="different question cohort", available=len(qrows), original=len(evaluator.questions)
            )
            continue
        packet_files[f] = {"status": "scored", "sha256": sha(path.read_bytes())}
        grouped = defaultdict(list)
        for q in qrows:
            candidates = q.get("arms", q)
            selected = arms or [
                a for a, packet in candidates.items() if isinstance(packet, dict) and "sources" in packet
            ]
            for a in selected:
                if a not in candidates:
                    continue
                packet = candidates[a]
                passes = evaluator.score(q["id"], packet)
                geometry = g[p, q["id"]]
                row = dict(
                    panel=p, file=f, arm=a, id=q["id"], geometry=geometry, complete=passes, tokens=packet["tokens"]
                )
                decisions.append(row)
                grouped[a, "all"].append(row)
                grouped[a, geometry].append(row)
                if geometry in {"fits_190", "fits_425_only"}:
                    grouped[a, "within_425"].append(row)
                elif geometry in {"separated_within_document", "multiple_documents"}:
                    grouped[a, "dispersed"].append(row)
        for (a, group), rs in grouped.items():
            counts.append(
                dict(
                    panel=p,
                    file=f,
                    arm=a,
                    geometry=group,
                    n=len(rs),
                    keyed=sum(z["complete"] is not None for z in rs),
                    complete=sum(z["complete"] is True for z in rs),
                    meanPacketTokens=round(mean(z["tokens"] for z in rs), 1),
                )
            )
    # Save immutable snapshots, then replace only the pointer to whichever stages are now available.
    result = dict(sourceLock=GEOMETRY_SEAL, packetFiles=packet_files, decisions=decisions, summary=counts)
    signature = sha(json.dumps(result, sort_keys=True, separators=(",", ":")).encode())
    save(OUT / "opening-snapshots" / (signature + ".json"), result)
    pointer = OUT / "openings-latest.json"
    tmp = pointer.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(snapshot=signature, counts=counts, packetFiles=packet_files), indent=2) + "\n")
    tmp.replace(pointer)
    print(signature, len(decisions), "receipt-verified opening comparisons")


if __name__ == "__main__":
    run()
