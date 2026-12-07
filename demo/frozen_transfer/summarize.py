"""Audit archived source packets, matched measurements, answer usage and blinded judgments."""

import argparse
import hashlib
import json
import statistics
from collections import defaultdict

from packets import ARMS, FIXTURE, RECORDS, render, source_tokens, token_count, write


def read(name):
    return json.loads((RECORDS / name).read_text())


def quantile(numbers, p):
    ordered = sorted(numbers)
    position = (len(ordered) - 1) * p
    low = int(position)
    return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (position - low)


def row_index(rows):
    result = {(r["id"], r["arm"]): r for r in rows}
    assert len(rows) == len(result)
    return result


def verify_sources(p, documents):
    base = p["sources"][: p["baseCount"]]
    added = p["sources"][p["baseCount"] :]
    assert source_tokens(added) == p["addedSourceTokens"]
    for s in p["sources"]:
        path = s["document"]
        lines = documents[path].splitlines()
        original = "\n".join(lines[s["start_line"] - 1 : s["end_line"]])
        if s.get("partial"):
            assert s["start_line"] == s["end_line"] and (original.startswith(s["text"]) or original.endswith(s["text"]))
        else:
            assert lines[s["start_line"] - 1 : s["end_line"]] == s["text"].splitlines()
    assert p["packet"] == render(base + added, p["additionalMetadata"])
    assert token_count(p["packet"]) == p["packetTokens"]


def facts_delivered(q, p):
    def delivered(anchor):
        return any(s["document"] == anchor["document"] and anchor["quote"] in s["text"] for s in p["sources"])

    return [all(delivered(e) for e in f["evidence"]) for f in q["facts"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=("luna", "sol"), default="luna")
    args = parser.parse_args()
    folder = RECORDS if args.tier == "luna" else RECORDS / "sol"
    packets = row_index(read("packets.json"))
    inventory = read("inventory.json")
    gold = {}
    docs = {}
    for lib, data in inventory.items():
        source_folder = FIXTURE / lib
        assert hashlib.sha256((source_folder / "gold.json").read_bytes()).hexdigest() == data["goldSHA256"]
        for orig, f in data["originals"].items():
            raw = (source_folder / "originals" / orig).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == f["sha256"]
            docs[orig] = raw.decode("utf8")
        for q in json.loads((source_folder / "gold.json").read_text()):
            assert q["id"] not in gold
            for fact in q["facts"]:
                for anchor in fact["evidence"]:
                    assert anchor["quote"] in docs[anchor["document"]]
            gold[q["id"]] = q
    answers = row_index(json.loads((folder / "answers.json").read_text()))
    assert set(answers) == set(packets)
    plan = json.loads((folder / "answer-plan.json").read_text())
    assert hashlib.sha256((RECORDS / "packets.json").read_bytes()).hexdigest() == plan["packetsSHA256"]
    assert len({a["receipt"]["thread"] for a in answers.values()}) == len(answers)
    grades = row_index(json.loads((folder / "answer-grades.json").read_text())["rows"])
    assert set(grades) == set(packets)
    timings = defaultdict(list)
    for r in read("search-timings.json"):
        timings[r["id"], r["arm"]].append(r["ms"])
    groups = defaultdict(list)
    cases = []
    for qid, q in gold.items():
        b, n, s = [packets[qid, arm] for arm in ARMS]
        assert all(p["sources"][: p["baseCount"]] == b["sources"] for p in (n, s))
        assert s["addedSourceTokens"] == n["addedSourceTokens"]
        for arm in ARMS:
            p, a, g = packets[qid, arm], answers[qid, arm], grades[qid, arm]
            verify_sources(p, docs)
            assert q["question"] == a["question"] == p["question"]
            assert hashlib.sha256(p["packet"].encode()).hexdigest() == a["packetSHA256"]
            assert a["status"] == "answered"
            local = statistics.median(timings[qid, arm])
            facts = facts_delivered(q, p)
            usage = a["usage"]
            row = dict(
                id=qid,
                arm=arm,
                library=p["library"],
                allGoldQuotes=all(facts),
                correctWithGoldEvidence=bool(g["correct"] and all(facts)),
                goldFacts=sum(facts),
                goldCount=len(facts),
                correct=g["correct"],
                supported=g["supported"],
                packetTokens=p["packetTokens"],
                addedSourceTokens=p["addedSourceTokens"],
                inputTokens=usage["input_tokens"],
                cachedInputTokens=usage.get("cached_input_tokens", 0),
                outputTokens=usage["output_tokens"],
                providerTokens=usage["input_tokens"] + usage["output_tokens"],
                searchMs=local,
                answerMs=a["elapsedMs"],
                combinedMs=local + a["elapsedMs"],
            )
            cases.append(row)
            groups[p["library"], arm].append(row)
            groups["both", arm].append(row)
    summary = {}
    for (lib, arm), rows in groups.items():
        totals = {
            k: sum(r[k] for r in rows)
            for k in (
                "allGoldQuotes",
                "correctWithGoldEvidence",
                "goldFacts",
                "goldCount",
                "correct",
                "supported",
                "packetTokens",
                "inputTokens",
                "cachedInputTokens",
                "outputTokens",
                "providerTokens",
                "answerMs",
                "combinedMs",
            )
        }
        for k in ("searchMs", "combinedMs"):
            vals = [r[k] for r in rows]
            for label, p in (("P50", 0.5), ("P95", 0.95)):
                totals[k + label] = quantile(vals, p)
        by_id = {r["id"]: r for r in rows}
        for control in ARMS:
            if arm == control:
                continue
            comparison = {}
            for metric in (
                "correct",
                "supported",
                "allGoldQuotes",
                "correctWithGoldEvidence",
                "combinedMs",
                "providerTokens",
            ):
                pairs = [(by_id[r["id"]][metric], r[metric]) for r in groups[lib, control]]
                comparison[metric] = dict(
                    greater=sum(a > b for a, b in pairs),
                    equal=sum(a == b for a, b in pairs),
                    smaller=sum(a < b for a, b in pairs),
                    medianDifference=statistics.median(a - b for a, b in pairs),
                )
            totals.setdefault("paired", {})[control] = comparison
        summary.setdefault(lib, {})[arm] = dict(n=len(rows), **totals)
    write(folder / "summary.json", dict(summary=summary, perQuestion=cases))
    for lib, arms in summary.items():
        print(
            lib,
            {
                arm: (v["allGoldQuotes"], v["correct"], v["supported"], v["providerTokens"], round(v["combinedMsP50"]))
                for arm, v in arms.items()
            },
        )


if __name__ == "__main__":
    main()
