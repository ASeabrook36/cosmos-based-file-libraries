"""Execute each suggested action in a fresh copy of its exact history and check its promised original evidence."""

import argparse
from collections import Counter
from pathlib import Path

from quota_cli import digest, encode, load, save
from run_native_depth import lines
from run_pilot import check_source_values
from select_native_guided_depth import build

from fli_demo.guided_library_mcp import GuidedLibraryServer


def candidate(corpus, prefix, suggestion, annotations, source):
    server = GuidedLibraryServer(corpus, "adaptive", 4)
    visible = set()
    try:
        for call in prefix:
            try:
                packet = server.call(call["tool"], call["arguments"])
            except (KeyError, ValueError):
                assert not call["successfulEvidence"]
                continue
            if call["successfulEvidence"]:
                assert digest(encode(packet).encode()) == call["sourceEquivalentPacketSHA256"]
                visible.update(lines(packet["sources"]))
        hint = suggestion["hint"]
        packet = server.call(hint["tool"], hint["arguments"])
        check_source_values(packet["sources"], corpus)
        delivered = lines(packet["sources"])
        new = delivered - visible
        nonblank = {(doc, n) for doc, n in new if source[doc][n - 1].strip()}
        if hint["tool"] == "open_section":
            assert packet["complete_section"] and hint["unseenNonblankLines"] == len(nonblank) > 0
        else:
            assert hint["tool"] == "inspect_context" and hint["unseenLines"] == len(new) > 0
        return {
            "tool": hint["tool"],
            "anchor": hint["arguments"]["citation"],
            "immediateNextCallMatch": suggestion["immediateNextCallMatch"],
            "newLines": len(new),
            "newNonblankLines": len(nonblank),
            "newlyCompleteAnnotatedFacts": sorted(
                k for k, spans in annotations.items() if not spans <= visible and spans <= (visible | delivered)
            ),
            "returnedOriginalRanges": [r["citation"] for r in packet["sources"]],
            "originalPacketSHA256": digest(encode(packet).encode()),
        }
    finally:
        server.library.db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--libraries", type=Path, required=True)
    p.add_argument("--scorecard", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    score = load(a.scorecard)
    assert build(a.libraries) == score["freeze"]["selection"]
    libraries = {}
    for name in score["freeze"]["selection"]["cohorts"]:
        library = a.libraries / name
        source = {f.name: f.read_text().splitlines() for f in (library / "corpus").glob("*.md")}
        cases = {r["id"]: r for r in load(library / "evaluation/gold.json")}
        libraries[name] = (library / "corpus", cases, source)
    outputs = []
    counts = {}
    for row in score["trials"]:
        q, cohort = row["id"], row["cohort"]
        corpus, cases, source = libraries[cohort]
        annotations = {
            c["id"]: {(e["file"], n) for e in c["evidence"] for n in range(e["start"], e["end"] + 1)}
            for c in cases[q]["claims"]
            if c.get("evidence") and not c.get("abstention")
        }
        offers = []
        for i, action in enumerate(row["calls"]):
            for suggestion in action.get("availableUnderGuidance", []):
                diagnostic = candidate(corpus, row["calls"][: i + 1], suggestion, annotations, source)
                offers.append({"searchCall": i + 1, **diagnostic})
        totals = counts.setdefault(row["model"], {}).setdefault(row["config"], Counter())
        totals["sessions"] += 1
        totals["sessionsWithSuggestions"] += bool(offers)
        totals["offeredOrHypotheticalSuggestions"] += len(offers)
        totals["sessionsWithAdditionalCompleteFactAvailable"] += any(o["newlyCompleteAnnotatedFacts"] for o in offers)
        for o in offers:
            complete = bool(o["newlyCompleteAnnotatedFacts"])
            totals["offersCompletingAdditionalListedFact"] += complete
            totals["exactFollowOfFactCompletingOffer"] += complete and o["immediateNextCallMatch"] == "exact"
            totals["sameAnchorFollowOfFactCompletingOffer"] += complete and o["immediateNextCallMatch"] != "unfollowed"
        outputs.append({"id": q, "model": row["model"], "config": row["config"], "offers": offers})
    save(
        a.output,
        {
            "scorecardSHA256": digest(a.scorecard.read_bytes()),
            "method": (
                "For each actual guided suggestion or corresponding unshown ordinary suggestion, replay the identical "
                "request prefix on a fresh source server. Check the reported count of new original lines. A positive "
                "annotated fact requires all listed spans, and alternative original evidence can establish the answer."
            ),
            "byModel": counts,
            "sessions": outputs,
        },
    )
    print(encode(counts))


if __name__ == "__main__":
    main()
