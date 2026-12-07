"""Aggregate the paired answer, source-opening and timing measurements by model and question kind."""

import argparse
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path

import capture

from fli_demo.verified_answer import save_presentation


def distribution(values):
    data = sorted(values)
    return {"n": len(data), "median": statistics.median(data), "min": min(data), "max": max(data)}


def grade_counts(rows):
    return {
        "n": len(rows),
        "literalCorrect": sum(r["literalCorrect"] for r in rows),
        "verifiedCorrect": sum(r["verifiedCorrect"] for r in rows),
        "literalSupported": sum(r["literalSupported"] for r in rows),
        "verifiedSupported": sum(r["verifiedSupported"] for r in rows),
        "gains": sum(r["verifiedSupported"] and not r["literalSupported"] for r in rows),
        "losses": sum(r["literalSupported"] and not r["verifiedSupported"] for r in rows),
        "answersWithLinks": sum(bool(r["links"]) for r in rows),
        "distinctLinks": sum(r["links"] for r in rows),
    }


def timing(rows):
    return {
        k: distribution([r[k] for r in rows])
        for k in (
            "wallSeconds",
            "cliSeconds",
            "hostSeconds",
            "evidenceCalls",
            "providerTokens",
            "inputTokens",
            "outputTokens",
        )
    }


def info(folder, tier, id_, mode):
    t = capture.read(folder / "trace.json")
    rec = capture.read(folder / "receipt.json")
    u = t["usage"]
    return {
        "tier": tier,
        "id": id_,
        "mode": mode,
        "filesSHA256": rec["files"]["trace.json"],
        "wallSeconds": t["elapsedSeconds"],
        "cliSeconds": rec["processMs"] / 1000,
        "hostSeconds": t["tableCitationSeconds"],
        "evidenceCalls": t["evidenceCalls"],
        "inputTokens": u["input_tokens"],
        "outputTokens": u["output_tokens"],
        "cachedInputTokens": u.get("cached_input_tokens", 0),
        "providerTokens": u["input_tokens"] + u["output_tokens"],
        "links": len(t["tableCitations"]["openings"]),
        "citationIssue": t["citationIssue"],
        "empty": not t["answer"],
    }


def measure(verify):
    reviews = capture.read(capture.OUT / "reviews.json")
    grades = {(r["tier"], r["id"], r["arm"]): r for r in reviews["rows"]}
    runtime_path = capture.OUT / "presentation-timing.json"
    durations = capture.read(runtime_path) if verify else {}
    primary, alternates = [], []
    threads = []
    truth = capture.gold()
    corpus = capture.corpus()
    for tier in capture.MODELS:
        for n, (qid, mode) in enumerate(capture.jobs(tier)):
            folder = capture.location(tier, qid, mode)
            row = info(folder, tier, qid, mode)
            trace = capture.read(folder / "trace.json")
            threads.append(trace["session"])
            row["kind"] = truth[qid]["kind"]
            if mode == "literal":
                alternates.append(row)
                continue
            for arm in ("literal", "verified"):
                g = grades[tier, qid, arm]
                row[arm + "Correct"] = g["correct"]
                row[arm + "Supported"] = g["supported"]
            key = tier + "/" + qid
            if not verify:
                durations[key] = {"literal": [], "verified": [], "literalTotal": [], "verifiedTotal": []}
                with tempfile.TemporaryDirectory() as temp:
                    for i in range(5):
                        modes = ["literal", "verified"] if (i + n) % 2 else ["verified", "literal"]
                        for flag in modes:
                            replay = dict(trace)
                            target = Path(temp) / f"{flag}-{i}.json"
                            start = time.perf_counter_ns()
                            save_presentation(corpus, replay, target, verified=flag == "verified")
                            durations[key][flag + "Total"].append((time.perf_counter_ns() - start) / 1e6)
                            durations[key][flag].append(replay["tableCitationSeconds"] * 1000)
                            result = replay["tableCitations"]
                            if flag == "verified":
                                assert result == trace["tableCitations"]
                            else:
                                assert not result["openings"]
            for field, suffix in (("presenterPairedDeltaMs", ""), ("savedTracePairedDeltaMs", "Total")):
                row[field] = statistics.median(
                    a - b
                    for a, b in zip(
                        durations[key]["verified" + suffix], durations[key]["literal" + suffix], strict=True
                    )
                )
            primary.append(row)
    assert len(set(threads)) == len(threads) == 46
    if not verify:
        capture.save(runtime_path, durations)
    kinds = sorted({r["kind"] for r in primary})
    by_model = {}
    for tier in capture.MODELS:
        chosen = [r for r in primary if r["tier"] == tier]
        by_model[tier] = {
            "all": grade_counts(chosen),
            "byKind": {k: grade_counts([r for r in chosen if r["kind"] == k]) for k in kinds},
            "timing": timing(chosen),
            "callsTaken": dict(Counter(r["evidenceCalls"] for r in chosen)),
            "totalProviderTokens": sum(r["providerTokens"] for r in chosen),
        }
    pindex = {(r["tier"], r["id"]): r for r in primary}
    controls = [pindex[r["tier"], r["id"]] for r in alternates]
    result = {
        "nQuestions": len(truth),
        "primaryAnswers": len(primary),
        "all": grade_counts(primary),
        "byKind": {k: grade_counts([r for r in primary if r["kind"] == k]) for k in kinds},
        "byModel": by_model,
        "pairedPresenterDeltaMs": distribution([r["presenterPairedDeltaMs"] for r in primary]),
        "savedTracePairedDeltaMs": distribution([r["savedTracePairedDeltaMs"] for r in primary]),
        "livePairs": {
            "verified": timing(controls),
            "literal": timing(alternates),
            "perQuestion": [
                {
                    "tier": p["tier"],
                    "id": p["id"],
                    "modelSecondsDelta": p["wallSeconds"] - other["wallSeconds"],
                    "processSecondsDelta": p["cliSeconds"] - other["cliSeconds"],
                    "tokensDelta": p["providerTokens"] - other["providerTokens"],
                }
                for p, other in zip(controls, alternates, strict=True)
            ],
        },
        "rows": primary,
        "supplemental": alternates,
        "reviewContexts": len(reviews["reviews"]),
        "distinctBlindCases": reviews["distinctCases"],
        "adjudications": len({r["caseId"] for r in reviews["rows"] if r["adjudicated"]}),
    }
    target = capture.OUT / "summary.json"
    if verify:
        # JSON object keys for call counts use the string representation of the count.
        import json

        assert json.loads(json.dumps(result)) == capture.read(target)
    else:
        capture.save(target, result)
    for k in ("all", "byKind", "pairedPresenterDeltaMs", "livePairs"):
        print(k, result[k])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    measure(cli.parse_args().verify)
