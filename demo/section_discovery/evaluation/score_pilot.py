"""Verify the frozen pilot, summarize paired outcomes and publish a portable trace."""

import argparse
import itertools
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import tiktoken
from quota_cli import MODEL, digest, encode, load, save, verify_events
from run_pilot import (
    ARMS,
    BASE,
    HERE,
    REPO,
    check_source_values,
    citations,
    delivered_span,
    opaque,
    original_rows,
    slug,
)

TOKENIZER = tiktoken.get_encoding("cl100k_base")


def covers(region, rows):
    needed = set(range(region["start"], region["end"] + 1))
    for row in rows:
        if row["document"] == region["file"]:
            needed.difference_update(range(row["start_line"], row["end_line"] + 1))
    return not needed


def verification_receipts(root):
    usage = Counter()
    seconds = attempts = failures = 0
    threads = set()
    receipts = sorted(root.rglob("receipt.json"))
    for filename in receipts:
        r = load(filename)
        folder = filename.parent
        assert r["provider"] == "ChatGPT-authenticated Codex" and r["model"] == MODEL
        assert digest((folder / r["output"]).read_bytes()) == r["outputHash"]
        assert digest((folder / "input.txt").read_bytes()) == r["inputHash"]
        assert digest(encode(load(folder / "schema.json")).encode()) == r["schemaHash"]
        assert digest((folder / f"events-{r['attempt']}.jsonl").read_bytes()) == r["eventsHash"]
        encoded_events = (folder / f"events-{r['attempt']}.jsonl").read_text()
        events = [json.loads(line) for line in encoded_events.splitlines() if line.startswith("{")]
        verify_events(events)
        turns = [e["usage"] for e in events if e["type"] == "turn.completed"]
        assert turns == [r["usage"]]
        messages = [
            e["item"]["text"] for e in events if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
        ]
        assert messages and json.loads(messages[-1]) == load(folder / r["output"])
        sessions = [e["thread_id"] for e in events if e["type"] == "thread.started"]
        assert len(sessions) == 1 and sessions[0] not in threads
        threads.add(sessions[0])
        usage.update(r["usage"])
        seconds += r["seconds"]
        attempts += r["attempt"]
        failures += r["attempt"] - 1
    return {
        "successfulCalls": len(receipts),
        "uniqueEphemeralSessions": len(threads),
        "attemptedCalls": attempts,
        "transportFailures": failures,
        "usage": dict(usage),
        "cumulativeModelSeconds": round(seconds, 3),
    }


def action_row(observation):
    result = observation["result"]
    sources = result.get("sources", [])
    return {
        "name": observation["name"],
        "arguments": observation["arguments"],
        "seconds": observation["seconds"],
        "sources": [
            {
                "document": v["document"],
                "citation": v["citation"],
                "sourceSHA256": v["source_sha256"],
                "reference": v["reference"],
                "headingPath": v["heading_path"],
            }
            for v in sources
        ],
        "sourceTokens": sum(len(TOKENIZER.encode(v["text"], disallowed_special=())) for v in sources),
        "resultTokens": len(TOKENIZER.encode(encode(result), disallowed_special=())),
        "sections": [
            {
                key: v[key]
                for key in ("document", "start_line", "end_line", "reference", "heading_path", "description")
                if key in v
            }
            for v in result.get("sections", [])
        ],
        **{k: result[k] for k in ("error", "complete_section", "next_start_line") if k in result},
    }


def coverage(item, gold, arm):
    observations = item["observations"]
    opening = 1 if arm == "passages" else 2
    rows = []
    findings = {
        claim["id"]: {"listedSourceFirstDelivered": None, "headingRank": None}
        for claim in gold["claims"]
        if not claim.get("abstention")
    }
    for i, obs in enumerate(observations):
        rows.extend(obs["result"].get("sources", []))
        for c in gold["claims"]:
            if c["id"] not in findings:
                continue
            entry = findings[c["id"]]
            if entry["listedSourceFirstDelivered"] is None and all(covers(e, rows) for e in c["evidence"]):
                entry["listedSourceFirstDelivered"] = {"index": i, "name": obs["name"], "opening": i < opening}
            if i == 1 and arm != "passages":
                for rank, section in enumerate(obs["result"].get("sections", []), 1):
                    if all(covers(e, [section]) for e in c["evidence"]):
                        entry["headingRank"] = rank
                        break
    return findings


def checks_and_trial(work, gold, job):
    q, arm, repeat = job
    item = load(work / "answers" / (slug(job) + ".json"))
    assert (item["id"], item["arm"], item["repeat"]) == job and item["question"] == gold["question"]
    nopen = 1 if arm == "passages" else 2
    assert item["observations"][0]["name"] == "search_passages" and item["observations"][0]["arguments"] == {
        "query": gold["question"]
    }
    assert len(item["observations"][0]["result"]["sources"]) <= 3
    if nopen == 2:
        assert item["observations"][1]["name"] == "find_sections" and item["observations"][1]["arguments"] == {
            "query": gold["question"]
        }
    assert 0 <= len(item["observations"]) - nopen <= 3
    check_source_values(original_rows(item), BASE / "corpus")
    found = coverage(item, gold, arm)
    answer_citations = citations(item["answer"])
    row_counts = [x for x in original_rows(item)]
    invalid = sorted(str(v) for v in answer_citations if not delivered_span(v, row_counts))
    folder = work / "reviews" / opaque(job)
    final = load(folder / "final.json")
    grade = final["grade"]
    assert "pass" in final
    assert final["pass"] == (
        all(c["correct"] and c["supported"] for c in grade["claims"]) and not grade["materialExtra"]
    )
    assert not invalid or not final["pass"]
    actions = [action_row(o) for o in item["observations"]]
    reviewers = [load(f) for f in sorted(folder.glob("grade-*.json"))]
    assert len(reviewers) == 2 + int(final["adjudicated"])
    return {
        "id": q,
        "arm": arm,
        "repeat": repeat,
        "category": gold["category"],
        "answer": item["answer"],
        "status": item["status"],
        "pass": final["pass"],
        "claims": grade["claims"],
        "materialExtra": grade["materialExtra"],
        "gradeReason": grade["reason"],
        "adjudicated": final["adjudicated"],
        "blindReviews": [
            {
                "wholePass": all(c["correct"] and c["supported"] for c in g["claims"]) and not g["materialExtra"],
                "claims": g["claims"],
                "reason": g["reason"],
                "invalidCitations": g["invalidAnswerCitations"],
                "invalidSupport": g["invalidSupport"],
                "materialExtra": g["materialExtra"],
            }
            for g in reviewers
        ],
        "coverage": found,
        "actions": actions,
        "invalidCitations": invalid,
        "sourceTokens": sum(a["sourceTokens"] for a in actions),
        "followupCalls": len(actions) - nopen,
        "reconstructedActiveTime": item.get("reconstructedActiveTime", False),
        "decisions": len(item["decisions"]),
        "modelCalls": [
            {"seconds": d["seconds"], "usage": d["usage"], "attempts": d["attempt"]} for d in item["decisions"]
        ],
        "usage": item["usage"],
        **{k: item[k] for k in ("wallSeconds", "modelSeconds", "mcpSeconds")},
    }


def summarize(rows):
    families = {}
    for category in sorted({x["category"] for x in rows}):
        subset = [r for r in rows if r["category"] == category]
        families[category] = {"passes": sum(x["pass"] for x in subset), "trials": len(subset)}
    groups = defaultdict(list)
    tokens = Counter()
    actions = Counter()
    for r in rows:
        groups[r["id"]].append(r["pass"])
        tokens.update(r["usage"])
        for x in r["actions"]:
            actions[x["name"]] += 1
    required = list(itertools.chain.from_iterable(r["coverage"].values() for r in rows))
    speed = sorted(r["wallSeconds"] for r in rows)
    return {
        "trials": len(rows),
        "strictPasses": sum(r["pass"] for r in rows),
        "families": families,
        "passesBothRepeats": sum(all(x) for x in groups.values()),
        "passesOneRepeat": sum(sum(x) == 1 for x in groups.values()),
        "passesNeitherRepeat": sum(not any(x) for x in groups.values()),
        "supportedFacts": sum(c["correct"] and c["supported"] for r in rows for c in r["claims"]),
        "requiredFacts": sum(len(r["claims"]) for r in rows),
        "positiveLabeledFacts": len(required),
        "initialLabeledRegionsDelivered": sum(
            bool(v["listedSourceFirstDelivered"] and v["listedSourceFirstDelivered"]["opening"]) for v in required
        ),
        "finalLabeledRegionsDelivered": sum(v["listedSourceFirstDelivered"] is not None for v in required),
        "inInitialSectionCandidates": sum(v["headingRank"] is not None for v in required),
        "toolCalls": dict(actions),
        "answeredAtOpening": sum(r["followupCalls"] == 0 for r in rows),
        "medianSeconds": round(statistics.median(speed), 2),
        "p95Seconds": round(statistics.quantiles(speed, n=20, method="inclusive")[18], 2),
        "totalSourceTokens": sum(r["sourceTokens"] for r in rows),
        "answeringUsage": dict(tokens),
        "answeringDecisions": sum(r["decisions"] for r in rows),
        "adjudications": sum(r["adjudicated"] for r in rows),
        "materialExtras": sum(r["materialExtra"] for r in rows),
        "invalidCitationTrials": sum(bool(r["invalidCitations"]) for r in rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=REPO / "records/local-section-discovery-pilot-20261203.json")
    args = parser.parse_args()
    work = args.work.resolve()
    gold = load(HERE / "gold.json")
    initial_freeze = load(work / "freeze.json")
    recovery = work / "freeze-recovery.json"
    freeze = load(recovery) if recovery.exists() else initial_freeze
    for path, h in freeze.items():
        assert digest((REPO / path).read_bytes()) == h, path
    jobs = [(q, arm, repeat) for q in gold for arm in ARMS for repeat in (1, 2)]
    primary = [checks_and_trial(work, q, (q["id"], arm, repeat)) for q, arm, repeat in jobs]
    assert len(primary) == 144
    for q in gold:
        first = {encode([s["citation"] for s in r["actions"][0]["sources"]]) for r in primary if r["id"] == q["id"]}
        assert len(first) == 1
    diagnostic = []
    missed = {r["id"] for r in primary if not r["pass"]}
    for q in sorted(missed):
        for repeat in (1, 2):
            job = (q, "oracle", repeat)
            d = load(work / "oracle" / (slug(job) + ".json"))
            check_source_values(original_rows(d), BASE / "corpus")
            verdict = load(work / "oracle-reviews" / opaque(job) / "final.json")
            diagnostic.append(
                {
                    "id": q,
                    "repeat": repeat,
                    "answer": d["answer"],
                    "pass": verdict["pass"],
                    "adjudicated": verdict["adjudicated"],
                    "claims": verdict["grade"]["claims"],
                    "materialExtra": verdict["grade"]["materialExtra"],
                    "citationsSupplied": [s["citation"] for s in original_rows(d)],
                }
            )
    paired = {}
    for a, b in itertools.combinations(ARMS, 2):
        counts = Counter()
        for q in gold:
            pts = {arm: sum(r["pass"] for r in primary if r["arm"] == arm and r["id"] == q["id"]) for arm in (a, b)}
            counts["ties" if pts[a] == pts[b] else (a if pts[a] > pts[b] else b)] += 1
        paired[a + "_versus_" + b] = {k: counts[k] for k in (a, b, "ties")}
    generators = work.parent / "descriptions" / "generation.json"
    generation = None
    if generators.exists():
        gd = load(generators)
        if gd["outputSHA256"] != digest((BASE / "descriptions.json").read_bytes()):
            raise ValueError("Description preparation receipt does not match tested descriptions")
        attempts = [a for doc in gd["documents"].values() for a in doc["attempts"]]
        tokens = Counter()
        for a in attempts:
            if a.get("usage"):
                tokens.update(a["usage"])
        generation = {
            "model": gd["model"],
            "authentication": gd["authentication"],
            "attemptedCalls": len(attempts),
            "usage": dict(tokens),
            "azureSpendUSD": gd["incrementalAzureSpendUSD"],
        }
    out = {
        "study": "Local MCP section discovery",
        "date": "2026-12-03",
        "model": MODEL,
        "reasoning": "medium",
        "azureSpendUSD": 0,
        "modelProvider": "ChatGPT-authenticated Codex",
        "passDefinition": (
            "All required facts correct and supported by delivered evidence (abstention-only exemption) "
            "with no material extras."
        ),
        "frozenInputs": freeze,
        "originalFreeze": initial_freeze,
        "harnessRecovery": {
            "recoveredAcceptedReplies": len(load(work / "recovery/recovered.json")) if recovery.exists() else 0,
            "method": "Retained original completed CLI replies for transport advisories; no replacement answers. "
            "Active times on resumed partial trials sum receipt and tool durations. All primary answers count.",
        }
        if recovery.exists()
        else None,
        "protocol": "demo/section_discovery/evaluation/protocol.md",
        "manifest": load(HERE / "manifest.json"),
        "questions": load(HERE / "questions.json"),
        "standaloneDiscoveryEvidence": False,
        "allOpeningPassageRanksIdentical": True,
        "byArm": {a: summarize([r for r in primary if r["arm"] == a]) for a in ARMS},
        "pairedQuestionOutcomes": paired,
        "trials": primary,
        "sourceOnlyDiagnostics": diagnostic,
        "providerReceipts": {
            n: verification_receipts(work / n) for n in ("decisions", "reviews", "oracle-decisions", "oracle-reviews")
        },
        "setup": {"descriptions": generation, "modelSmoke": verification_receipts(work / "smoke" / "codex")},
        "quotaWindows": {p.name: load(p) for p in sorted(work.glob("quota-*.json"))},
        "speedAndCostScope": (
            "Warm local MCP server and concurrent Codex CLI. End-to-end trial latency includes initial retrieval "
            "and assistant decisions. CLI tokens include prompt history and model overhead. Cash pricing, Azure "
            "performance and Cosmos request units were not measured."
        ),
    }
    save(args.output, out)
    print(encode({a: (s["strictPasses"], s["trials"]) for a, s in out["byArm"].items()}))


if __name__ == "__main__":
    main()
