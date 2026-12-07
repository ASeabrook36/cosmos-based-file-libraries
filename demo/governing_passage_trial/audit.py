"""Recompute exact source coverage and matched answer outcomes on the locked library."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import tiktoken

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "records/governing-passage-trial-20261206"
FIXTURE = HERE / "fixture"
ARMS = ("nearby", "governing")
ENC = tiktoken.get_encoding("cl100k_base")


def read(path):
    return json.loads(path.read_bytes())


def save(path, value, verify):
    if verify:
        assert read(path) == value, path
    else:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def merge(intervals):
    combined = []
    for start, end in sorted(intervals):
        if combined and start <= combined[-1][1]:
            combined[-1][1] = max(combined[-1][1], end)
        else:
            combined.append([start, end])
    return combined


def covered(bounds, intervals, original):
    """Every non-whitespace character of the witness must be present at its original offset."""
    start, end = bounds
    cursor = start
    for lo, hi in intervals:
        if hi <= cursor or lo >= end:
            continue
        if original[cursor : max(cursor, lo)].strip():
            return False
        cursor = max(cursor, min(end, hi))
    return not original[cursor:end].strip()


def offsets(text):
    starts = [0]
    for line in text.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    return starts


def located(row, docs, field, positions, digests):
    name = row["document"]
    assert name in docs
    if field == "text" and "source_sha256" in row:
        assert row["source_sha256"] == digests[name]
    lo, hi = row["start_line"], row["end_line"]
    assert 1 <= lo <= hi < len(positions[name])
    start, end = positions[name][lo - 1], positions[name][hi]
    within = docs[name][start:end]
    if field == "text" and "start_char" in row:
        a, b = row["start_char"], row["end_char"]
        assert lo == hi and 0 <= a <= b <= len(within.rstrip("\r\n"))
        assert within[a:b] == row[field]
        return name, (start + a, start + b)
    snippet = row[field].strip()
    assert snippet, (name, lo, hi)
    occurrences = list(re.finditer(re.escape(snippet), within))
    assert len(occurrences) == 1, (name, lo, hi, snippet[:60])
    at = start + occurrences[0].start()
    return name, (at, at + len(snippet))


def pool(rows, docs, positions, digests):
    parts = defaultdict(list)
    for row in rows:
        name, bounds = located(row, docs, "text", positions, digests)
        parts[name].append(bounds)
    return {name: merge(chunks) for name, chunks in parts.items()}


def packet_audit(packets, questions, *, fixture=FIXTURE):
    corpus = fixture / "corpus"
    data = {p.name: p.read_bytes() for p in corpus.glob("*.md")}
    digests = {d: hashlib.sha256(raw).hexdigest() for d, raw in data.items()}
    docs = {d: raw.decode() for d, raw in data.items()}
    positions = {d: offsets(s) for d, s in docs.items()}
    rows = []
    for packet in packets:
        q = questions[packet["id"]]
        assert q["question"] == packet["question"]
        keys = [[located(e, docs, "quote", positions, digests) for e in f["evidence"]] for f in q["facts"]]
        assert all(keys) and keys
        pools = {k: pool(packet[k]["sources"], docs, positions, digests) for k in ARMS}
        pools["base"] = pool(packet["base"], docs, positions, digests)
        facts = {}
        for arm, available in pools.items():
            facts[arm] = [all(covered(span, available.get(doc, []), docs[doc]) for doc, span in fact) for fact in keys]
        token_counts = {k: len(ENC.encode(packet[k]["text"], disallowed_special=())) for k in ARMS}
        for k in ARMS:
            assert token_counts[k] == packet[k]["tokens"]
            for s in packet[k]["sources"]:
                address = f"{s['document']}:L{s['start_line']}-L{s['end_line']}"
                left = "… " if s.get("start_char") else ""
                assert f"{address} | {left}{s['text']}" in packet[k]["text"]
            for doc, spans in pools["base"].items():
                assert all(covered(span, pools[k].get(doc, []), docs[doc]) for span in spans)
        missing = set()
        base = pools["base"]
        for f in q["facts"]:
            for e in f["evidence"]:
                doc, span = located(e, docs, "quote", positions, digests)
                if not covered(span, base.get(doc, []), docs[doc]):
                    missing.update((doc, n) for n in range(e["start_line"], e["end_line"] + 1))
        formatted = []
        for r in packet["base"]:
            left = "… " if r.get("start_char") else ""
            right = " …" if r.get("right_clipped", r["partial"]) else ""
            formatted.append(r["citation"] + " | " + left + r["text"] + right)
        assert all(packet[k]["text"].startswith("\n".join(formatted)) for k in ARMS)
        for doc, line in sorted(missing):
            text = docs[doc][positions[doc][line - 1] : positions[doc][line]].rstrip("\r\n")
            formatted.append(f"{doc}:L{line}-L{line} | {text}")
        required_tokens = len(ENC.encode("\n".join(formatted), disallowed_special=()))
        rows.append(
            {
                "id": q["id"],
                "genre": q["genre"],
                "kind": q["kind"],
                "identical": packet["nearby"]["text"] == packet["governing"]["text"],
                "tokens": token_counts,
                "factKeyCovered": facts,
                "completeKey": {k: all(v) for k, v in facts.items()},
                "relationCount": len(packet["relations"]),
                "sameFileFullWitnessFits": all(doc in base for doc, _ in missing)
                and required_tokens <= token_counts["governing"],
                "fullWitnessAndBaseTokens": required_tokens,
            }
        )
    assert {r["id"] for r in rows} == set(questions) and len(rows) == len(questions)
    return rows


def group_rows(rows):
    yield "all", rows
    for field in ("genre", "kind", "identical"):
        for key in sorted({r[field] for r in rows}):
            yield f"{field}/{key}", [r for r in rows if r[field] == key]


def packet_totals(rows):
    return {
        "questions": len(rows),
        "base": sum(r["completeKey"]["base"] for r in rows),
        "nearby": sum(r["completeKey"]["nearby"] for r in rows),
        "governing": sum(r["completeKey"]["governing"] for r in rows),
        "newlyComplete": sum(r["completeKey"]["governing"] and not r["completeKey"]["nearby"] for r in rows),
        "lostComplete": sum(r["completeKey"]["nearby"] and not r["completeKey"]["governing"] for r in rows),
        "identical": sum(r["identical"] for r in rows),
        "relationCount": sum(r["relationCount"] for r in rows),
        "sameFileFullWitnessFits": sum(r["sameFileFullWitnessFits"] for r in rows),
        "maxTokenMismatch": max(abs(r["tokens"]["nearby"] - r["tokens"]["governing"]) for r in rows),
    }


def paired_stats(rows):
    result = {"questions": len(rows)}
    for metric in ("correct", "supported"):
        n = [r["nearby"][metric] for r in rows]
        g = [r["governing"][metric] for r in rows]
        result[metric] = {
            "nearby": sum(n),
            "governing": sum(g),
            "gains": sum(b and not a for a, b in zip(n, g, strict=True)),
            "losses": sum(a and not b for a, b in zip(n, g, strict=True)),
        }
    for metric in ("input", "cached", "output", "elapsedMs"):
        n = [r["nearby"][metric] for r in rows]
        g = [r["governing"][metric] for r in rows]
        result[metric] = {k: {"total": sum(x), "median": median(x)} for k, x in zip(ARMS, (n, g), strict=True)}
        result[metric]["medianPairedChange"] = median(b - a for a, b in zip(n, g, strict=True))
    return result


def answer_stats(packet_rows, *, out=OUT):
    reviews = {(r["id"], r["tier"], r["arm"]): r for r in read(out / "reviews.json")["rows"]}
    answers = {(r["id"], r["tier"], r["arm"]): r for r in read(out / "answers.json")}
    assert reviews.keys() == answers.keys()
    tiers = sorted({key[1] for key in answers})
    assert len(tiers) == 2 and len(answers) == len(packet_rows) * len(ARMS) * len(tiers)
    by_tier = {}
    differences = defaultdict(list)
    for tier in tiers:
        joins = []
        for p in packet_rows:
            r = {k: p[k] for k in ("id", "genre", "kind", "identical")}
            for arm in ARMS:
                key = (p["id"], tier, arm)
                a, g = answers[key], reviews[key]
                u = a["usage"]
                r[arm] = dict(
                    correct=g["correct"],
                    supported=g["supported"],
                    input=u["input_tokens"],
                    output=u["output_tokens"],
                    cached=u.get("cached_input_tokens", 0),
                    elapsedMs=a["elapsedMs"],
                )
            differences[p["id"]].append(int(r["governing"]["supported"]) - int(r["nearby"]["supported"]))
            joins.append(r)
        by_tier[tier] = {k: paired_stats(subset) for k, subset in group_rows(joins)}
    return {
        "tiers": tiers,
        "byModel": by_tier,
        "crossModelSupportDifferences": {i: d for i, d in sorted(differences.items())},
        "crossModelPatternCounts": dict(Counter(str(tuple(d)) for d in differences.values())),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--answers", action="store_true")
    cli.add_argument("--v2", action="store_true", help="Use the second independently selected library")
    cli.add_argument("--selector", action="store_true", help="Audit the optional model selector on the second library")
    opts = cli.parse_args()
    fixture = HERE / "holdout_v2" if opts.v2 or opts.selector else FIXTURE
    out = OUT / "small-selector" if opts.selector else OUT / "transfer-v2" if opts.v2 else OUT
    questions = {q["id"]: q for q in read(fixture / "gold.json")}
    rows = packet_audit(read(out / "packets.json"), questions, fixture=fixture)
    totals = {k: packet_totals(v) for k, v in group_rows(rows)}
    save(out / "source-audit.json", {"byQuestion": rows, "groups": totals}, opts.verify)
    print("Original-source evidence", totals["all"])
    if opts.answers:
        result = answer_stats(rows, out=out)
        save(out / "paired-audit.json", result, opts.verify)
        for tier in result["tiers"]:
            print(tier, result["byModel"][tier]["all"]["supported"])


if __name__ == "__main__":
    main()
