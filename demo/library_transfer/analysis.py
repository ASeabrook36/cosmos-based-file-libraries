"""Paired source exposure and blinded answer outcomes for a sealed transfer study."""

import argparse
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np


def read(p):
    return json.loads(p.read_bytes())


def visible(ranges, ref, lines):
    doc, lo, hi = ref["document"], ref["start_line"], ref["end_line"]
    quote = ref.get("quote")
    pieces = []
    for n in range(lo, hi + 1):
        original = lines[doc][n - 1]
        intervals = sorted(ranges.get((doc, n), ()))
        merged = []
        for a, b in intervals:
            if merged and not original[merged[-1][1] : a].strip():
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        if not merged and original.strip():
            return False
        pieces.append(" <gap> ".join(original[a:b] for a, b in merged))
    expected = quote if quote else " ".join(lines[doc][lo - 1 : hi])
    return " ".join(expected.split()) in " ".join(" ".join(pieces).split())


def packet_result(q, packet, lines):
    key = q["facts"]
    originals = packet["sources"]
    ranges = defaultdict(list)
    for s in originals:
        start, end, doc = s["start_line"], s["end_line"], s["document"]
        for i, n in enumerate(range(start, end + 1)):
            t = s["text"].splitlines()[i]
            a = s.get("start_char", lines[doc][n - 1].find(t)) if start == end else lines[doc][n - 1].find(t)
            assert a >= 0 and lines[doc][n - 1][a : a + len(t)] == t
            ranges[doc, n].append((a, a + len(t)))
    all_supported, docs_hit = True, True
    docs = {k[0] for k in ranges}
    for fact in key:
        variants = [fact["evidence"]] + fact.get("alternatives", [])
        choices = [v for v in variants if v]
        if not choices:
            return {}
        docs_hit &= any(all(r["document"] in docs for r in vs) for vs in choices)
        all_supported &= any(all(visible(ranges, r, lines) for r in vs) for vs in choices)
    return {"keyedDocumentsExposed": docs_hit, "wholeWitnessesExposed": all_supported}


def paired(rows, base, arm, cluster):
    # Both models for one question, and two questions from a published document, share a draw.
    # Draw clusters within family to keep the known family mixture stable.
    groups = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    genre = defaultdict(list)
    tier = defaultdict(list)
    for (tier_name, qid), pair in rows.items():
        a, b = pair[arm], pair[base]
        delta = int(a["supported"]) - int(b["supported"])
        counts[delta] += 1
        family = a["genre"]
        groups[family][cluster[qid]].append(delta)
        genre[family].append(delta)
        tier[tier_name].append(delta)
    rng = np.random.default_rng(6172026)
    sums = np.zeros(10000)
    denominators = np.zeros(10000)
    for values in groups.values():
        totals = np.array([sum(v) for v in values.values()])
        sizes = np.array([len(v) for v in values.values()])
        draw = rng.integers(len(sizes), size=(10000, len(sizes)))
        sums += totals[draw].sum(axis=1)
        denominators += sizes[draw].sum(axis=1)
    interval = np.quantile(sums / denominators, [0.025, 0.975])

    family_totals = np.array([sum(v) for v in genre.values()])
    family_sizes = np.array([len(v) for v in genre.values()])
    draw = rng.integers(len(genre), size=(10000, len(genre)))
    family_interval = np.quantile(family_totals[draw].sum(axis=1) / family_sizes[draw].sum(axis=1), [0.025, 0.975])

    def avg(vs):
        return round(100 * statistics.mean(vs), 2)

    return {
        "wins": counts[1],
        "losses": counts[-1],
        "ties": counts[0],
        "gainPP": round(100 * (counts[1] - counts[-1]) / sum(counts.values()), 2),
        "pairedClusterBootstrap95PP": [round(float(i) * 100, 2) for i in interval],
        "familiesPP": {g: avg(v) for g, v in genre.items()},
        "familyResample95PP": [round(float(x) * 100, 2) for x in family_interval],
        "leaveOneFamilyOutPP": {g: avg([x for other, ys in genre.items() if other != g for x in ys]) for g in genre}
        if len(genre) > 1
        else {},
        "tiersPP": {g: avg(v) for g, v in tier.items()},
        "clusters": sum(len(v) for v in groups.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--exclude", nargs="*", default=[])
    parser.add_argument("--reader-packets", type=Path)
    a = parser.parse_args()
    stage = a.stage
    d = read(stage / "design.json")
    fixture = Path(d["fixture"])
    arms = d["arms"]
    gold = {q["id"]: q for q in read(fixture / "gold.json") if q["id"] not in a.exclude}
    packets = [r for r in read(stage / "packets.json") if r["id"] in gold]
    gold = {r["id"]: gold[r["id"]] for r in packets}
    lines = {
        p.relative_to(fixture / "corpus").as_posix(): p.read_text().splitlines()
        for p in (fixture / "corpus").rglob("*.md")
    }
    clusters = {}
    standalone = fixture / "candidates.json"
    authored_sources = {}
    if standalone.is_file():
        authored_sources = {r["id"]: r["sourceDocument"] for r in read(standalone) if "sourceDocument" in r}
    for q in gold.values():
        if q["id"] in authored_sources:
            clusters[q["id"]] = authored_sources[q["id"]]
        elif "upstreamQuestion" in q:
            # Named-file questions, including benchmarks without coordinate labels.
            titles = read(fixture / "provenance.json")["files"]
            matches = [n for n, v in titles.items() if q["question"].startswith("Source: " + v["title"] + ". ")]
            assert len(matches) == 1
            clusters[q["id"]] = matches[0]
        else:
            clusters[q["id"]] = q["id"]
    raw_file = a.reader_packets or stage / "reader-packets.json"
    raw = {r["id"]: r["arms"] for r in read(raw_file)} if raw_file.is_file() else {}
    report = {"stage": d["stage"], "questions": len(gold), "excluded": a.exclude, "byArm": {}, "comparisons": {}}
    for arm in arms:
        by_genre = defaultdict(list)
        by_name = defaultdict(list)
        sizes = []
        times = []
        for r in packets:
            q = gold[r["id"]]
            p = r[arm]
            sizes.append(p["tokens"])
            for k, v in packet_result(q, p, lines).items():
                by_name[k].append(v)
                if k == "wholeWitnessesExposed":
                    by_genre[q["genre"]].append(v)
            timing = raw.get(q["id"], {}).get(arm, {}).get("retrievalMs")
            if timing is not None:
                times.append(timing)
        report["byArm"][arm] = {
            "evidenceTokensMean": round(statistics.mean(sizes), 1),
            "referenceExposure": {k: {"yes": sum(v), "total": len(v)} for k, v in by_name.items()},
            "wholeWitnessesByFamily": {k: [sum(v), len(v)] for k, v in by_genre.items()},
        }
        if times:
            report["byArm"][arm]["lookupMsP50P95"] = [round(float(x), 2) for x in np.quantile(times, [0.5, 0.95])]
    if (stage / "reviews.json").is_file():
        answers = {(r["tier"], r["id"], r["arm"]): r for r in read(stage / "answers.json")}
        matched = defaultdict(dict)
        sub = defaultdict(list)
        for row in read(stage / "reviews.json")["rows"]:
            tier, qid, arm = row["tier"], row["id"], row["arm"]
            if qid not in gold:
                continue
            v = {**row, **answers[tier, qid, arm], "genre": gold[qid]["genre"]}
            matched[tier, qid][arm] = v
            sub[arm, tier].append(v)
        for (arm, tier), vs in sub.items():
            report["byArm"][arm].setdefault("models", {})[tier] = {
                "correct": sum(v["correct"] for v in vs),
                "supported": sum(v["supported"] for v in vs),
                "n": len(vs),
                "meanProviderTokens": {
                    k: round(sum(v["usage"].get(k, 0) for v in vs) / len(vs), 1)
                    for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
                },
                "meanAnswerSeconds": round(statistics.mean(v["elapsedMs"] for v in vs) / 1000, 2),
                "p50p95AnswerSeconds": [
                    round(float(x) / 1000, 2) for x in np.quantile([v["elapsedMs"] for v in vs], [0.5, 0.95])
                ],
                "meanFollowups": round(statistics.mean(v.get("followupCalls", 0) for v in vs), 3),
            }
        for arm in arms:
            if arm in ("flat", "nearby"):
                continue
            for base in [b for b in ("flat", "nearby", "structure") if b in arms and b != arm]:
                report["comparisons"][arm + " vs " + base] = paired(matched, base, arm, clusters)
        report["reviewsSHA256"] = hashlib.sha256((stage / "reviews.json").read_bytes()).hexdigest()
    serialized = json.dumps(report, indent=2) + "\n"
    if a.out:
        a.out.write_text(serialized)
    else:
        print(serialized)


if __name__ == "__main__":
    main()
