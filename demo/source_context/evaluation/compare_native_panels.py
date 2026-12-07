"""Summarize paired outcomes and actual tool choices in the two frozen native agent panels."""

import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def per_trial(t):
    cells = t["grade"]["claims"]
    return bool(cells) and all(c["correct"] for c in cells) and not t["grade"]["materialExtra"]


def compare(result, gold, pairs):
    panel = result["trials"]
    by_model = {}
    for model in sorted({t["model"] for t in panel}):
        rows = [t for t in panel if t["model"] == model]
        by_config = defaultdict(dict)
        for t in rows:
            by_config[t["config"]][t["id"]] = t
        arms = {}
        for name, jobs in by_config.items():
            groups = defaultdict(Counter)
            paths = Counter()
            usage = Counter()
            tools_in_sessions = Counter()
            source_support = Counter()
            for q, t in jobs.items():
                c = groups[gold[q]["category"]]
                c["n"] += 1
                c["strict"] += int(t["pass"])
                c["semantic"] += int(per_trial(t))
                paths[" → ".join(call["tool"] for call in t["tools"]) or "(none)"] += 1
                tools_in_sessions.update({call["tool"] for call in t["tools"] if "packetSHA256" in call})
                for fact in t["grade"]["claims"]:
                    source_support["requested"] += 1
                    source_support["correct"] += int(fact["correct"])
                    source_support["correctAndSupported"] += int(fact["correct"] and fact["supported"])
                usage.update(t["usage"])
            tokens = [sum(v.get("visiblePacketTokens", 0) for v in t["tools"]) for t in jobs.values()]
            arms[name] = {
                "questions": len(jobs),
                "strict": sum(t["pass"] for t in jobs.values()),
                "semantic": sum(per_trial(t) for t in jobs.values()),
                "requestedFacts": dict(source_support),
                "byQuestionType": {k: dict(v) for k, v in sorted(groups.items())},
                "actualToolPaths": dict(paths),
                "sessionsWithEvidenceFromTool": dict(tools_in_sessions),
                "toolCalls": sum(len(t["tools"]) for t in jobs.values()),
                "unsuccessfulToolCalls": sum("packetSHA256" not in c for t in jobs.values() for c in t["tools"]),
                "providerTokens": dict(usage),
                "meanVisibleToolTokens": round(statistics.mean(tokens), 1),
                "medianSessionSeconds": round(statistics.median(t["elapsedSeconds"] for t in jobs.values()), 3),
                "invalidCitationSessions": sum(
                    bool(t["citationIssue"] or t["grade"]["invalidAnswerCitations"]) for t in jobs.values()
                ),
                "transportFailures": sum(t["attemptStatus"] != "completed" for t in jobs.values()),
            }
        comps = {}
        for a, b in pairs:
            x, y = by_config[a], by_config[b]
            assert sorted(x) == sorted(y) == sorted(gold)
            win = [k for k in sorted(x) if not x[k]["pass"] and y[k]["pass"]]
            loss = [k for k in sorted(x) if x[k]["pass"] and not y[k]["pass"]]
            n = len(win) + len(loss)
            p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(len(win), len(loss)) + 1)) / 2**n) if n else 1.0
            comps[a + " → " + b] = {
                "questions": len(x),
                "wins": win,
                "losses": loss,
                "ties": len(x) - n,
                "netPercentagePoints": round(100 * (len(win) - len(loss)) / len(x), 2),
                "exactPairedTwoSidedP": round(p, 6),
            }
        by_model[model] = {"arms": arms, "pairedStrict": comps}
    return by_model


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--study", type=Path, required=True)
    p.add_argument("--pair", action="append", required=True, help="left,right, e.g. family,family_typed")
    a = p.parse_args()
    gold = {q["id"]: q for q in json.loads((a.study / "evaluation/gold.json").read_bytes())}
    out = compare(json.loads(a.evidence.read_bytes()), gold, [s.split(",") for s in a.pair])
    print(json.dumps(out, indent=2, ensure_ascii=False))
