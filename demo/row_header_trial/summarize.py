"""Join verified source openings, model-issued citations, blinded grades, token use and timings."""

import json
import statistics

import prepare

RECORD = prepare.RECORD


def read(name):
    return json.loads((RECORD / name).read_bytes())


def compare(pairs, field):
    deltas = [int(b[field]) - int(a[field]) for a, b in pairs]
    return dict(wins=deltas.count(1), losses=deltas.count(-1), tied=deltas.count(0))


def main():
    packets = {(p["id"], p["arm"]): p for p in read("packets.json")}
    grade = read("reviews.json")
    grades = {(p["tier"], p["id"], p["arm"]): p for p in grade["rows"]}
    golds = {q["id"]: q for path in (prepare.HERE / "fixture").glob("*/gold.json") for q in prepare.read(path)}
    source_audit = read("packet-audit.json")
    independently_checked = read("source-audit.json")
    assert independently_checked["packetsSHA256"] == prepare.sha((RECORD / "packets.json").read_bytes())
    for family, d in source_audit["families"].items():
        assert d["goldHash"] == prepare.sha((prepare.HERE / "fixture" / family / "gold.json").read_bytes())
        for doc, rec in d["originals"].items():
            assert prepare.sha((prepare.HERE / "fixture" / family / "originals" / doc).read_bytes()) == rec["sha256"]
    results = []
    for tier in ("luna", "sol"):
        for a in read(f"{tier}/answers.json"):
            qid, arm = a["id"], a["arm"]
            p = packets[qid, arm]
            g = grades[tier, qid, arm]
            quote_facts = [
                all(
                    any(s["document"] == e["document"] and e["quote"] in s["text"] for s in p["sources"])
                    for e in fact["evidence"]
                )
                for fact in golds[qid]["facts"]
            ]
            assert a["packetSHA256"] == prepare.sha(p["packet"].encode())
            used = g["used"]
            requested_ids = {
                token for fact in independently_checked["cases"][qid]["facts"] for token in fact["linkedIds"]
            }
            results.append(
                dict(
                    id=qid,
                    arm=arm,
                    tier=tier,
                    family=p["family"],
                    correct=g["correct"],
                    supported=g["supported"],
                    allKeyQuotes=all(quote_facts),
                    issued=len(p["resolutions"]),
                    usedLinked=any(t in p["resolutions"] for t in used),
                    citedAllKeyRowsByToken=bool(requested_ids) and requested_ids <= (set(used) & set(p["resolutions"])),
                    unresolved=g["unresolved"],
                    nCitedRows=len(set(used) & set(p["resolutions"])),
                    packetTokens=p["packetTokens"],
                    elapsedMs=a["elapsedMs"],
                    inputTokens=a["usage"]["input_tokens"],
                    outputTokens=a["usage"]["output_tokens"],
                    cachedInputTokens=a["usage"].get("cached_input_tokens", 0),
                    providerTokens=a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
                )
            )
    groups = {}
    for tier in ("luna", "sol"):
        groups[tier] = {}
        for group in ("all", *sorted(source_audit["families"])):
            rows = [r for r in results if r["tier"] == tier and (group == "all" or group == r["family"])]
            arms = {}
            for arm in ("current", "linked"):
                byarm = [r for r in rows if r["arm"] == arm]
                values = {
                    k: sum(r[k] for r in byarm)
                    for k in (
                        "correct",
                        "supported",
                        "allKeyQuotes",
                        "usedLinked",
                        "citedAllKeyRowsByToken",
                        "packetTokens",
                        "inputTokens",
                        "outputTokens",
                        "cachedInputTokens",
                        "providerTokens",
                        "nCitedRows",
                    )
                }
                arms[arm] = dict(
                    n=len(byarm),
                    **values,
                    unresolvedTokens=sum(len(r["unresolved"]) for r in byarm),
                    medianMs=statistics.median(r["elapsedMs"] for r in byarm),
                )
            indexed = {(r["id"], r["arm"]): r for r in rows}
            pairs = [(r, indexed[r["id"], "linked"]) for r in rows if r["arm"] == "current"]
            arms["paired"] = {field: compare(pairs, field) for field in ("correct", "supported")}
            groups[tier][group] = arms
    out = dict(
        byModel=groups,
        perQuestion=results,
        uniqueQuestions=len(golds),
        caseReviews=grade["distinctCases"],
        adjudicatedDistinct=len({r["caseId"] for r in grades.values() if r["adjudicated"]}),
        allOffered=sum(len(p["resolutions"]) for p in packets.values()),
        distinctOffered=len({t for p in packets.values() for t in p["resolutions"]}),
    )
    prepare.save(RECORD / "summary.json", out)
    for tier, groups_for_tier in groups.items():
        print(
            tier,
            {
                group: {arm: (v["correct"], v["supported"], v["n"]) for arm, v in arms.items() if arm != "paired"}
                for group, arms in groups_for_tier.items()
            },
        )


if __name__ == "__main__":
    main()
