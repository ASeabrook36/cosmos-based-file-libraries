"""Audit scoped citation display and report paired supported answers and observed costs on each cleared panel."""

import argparse
import re
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer import analysis

from . import study

LABEL = re.compile(r"^\[(?:(.+):)?L(\d+)(?:-L(\d+))?\]$")


def validate_labels(view, known):
    cards = []
    current = None
    for line in view["text"].splitlines():
        m = LABEL.fullmatch(line)
        if m and (m[1] is None or m[1] in known):
            if m[1]:
                current = m[1]
            assert current in known
            cards.append([current, int(m[2]), int(m[3] or m[2]), []])
        elif cards:
            cards[-1][-1].append(line)
        else:
            assert not line.strip()
    for source in view["sources"]:
        matches = [
            card
            for card in cards
            if source["document"] == card[0] and card[1] <= source["start_line"] <= source["end_line"] <= card[2]
        ]
        assert any(source["text"] in "\n".join(c[-1]) for c in matches), source
    return len(cards)


def abbr(values):
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in values.items()}


def metrics(rows):
    n = len(rows)
    return abbr(
        dict(
            n=n,
            correct=sum(x["correct"] for x in rows),
            fullySupported=sum(x["supported"] for x in rows),
            materialWrongExtras=sum(x["decision"]["extraWrong"] for x in rows),
            materialUnsupportedExtras=sum(x["decision"]["extraUnsupported"] for x in rows),
            correctWithoutFullSupport=sum(x["correct"] and not x["supported"] for x in rows),
            meanEvidenceTokens=mean(x["packetTokens"] for x in rows),
            meanInputTokens=mean(x["usage"]["input_tokens"] for x in rows),
            medianInputTokens=median(x["usage"]["input_tokens"] for x in rows),
            medianProviderTotalTokens=median(x["usage"]["input_tokens"] + x["usage"]["output_tokens"] for x in rows),
            maxProviderInputTokens=max(x["usage"]["input_tokens"] for x in rows),
            meanCachedInputTokens=mean(x["usage"]["cached_input_tokens"] for x in rows),
            meanOutputTokens=mean(x["usage"]["output_tokens"] for x in rows),
            meanProviderTotalTokens=mean(x["usage"]["input_tokens"] + x["usage"]["output_tokens"] for x in rows),
            medianNativeSeconds=median(x["elapsedMs"] for x in rows) / 1000,
            meanNativeSeconds=mean(x["elapsedMs"] for x in rows) / 1000,
            medianLookupMs=median(x["retrievalMs"] for x in rows),
        )
    )


def audit(panel, graded):
    base = study.root_for("compact-" + panel)
    matched = study.root_for("compact-" + panel + "-matched")
    design, full = study.verify_seal(base)
    _, fixed = study.verify_seal(matched)
    fixture = study.ROOT / design["fixture"]
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    known = {p.relative_to(fixture / "corpus").as_posix() for p in (fixture / "corpus").rglob("*") if p.is_file()}
    raw = {r["id"]: r["arms"] for r in study.read(study.root_for(panel) / "reader-packets.json")}
    raw_c = {r["id"]: r["arms"] for r in study.read(base / "compact-reader-packets.json")}
    lines = {d: (fixture / "corpus" / d).read_text().splitlines() for d in known}
    labels = 0
    exposures = defaultdict(list)
    sizes = defaultdict(list)
    for qid, q in full.items():
        assert q["compact"] == fixed[qid]["compact"]
        labels += validate_labels(q["compact"], known)
        assert all(
            fixed[qid][a + "_matched"]["tokens"] <= max(q["compact"]["tokens"], 48)
            for a in ("flat", "nearby", "structure")
        )
        for a in ["compact", "flat", "nearby", "structure", "flat_matched", "nearby_matched", "structure_matched"]:
            v = q.get(a, fixed[qid].get(a))
            witness = analysis.packet_result(gold[qid], v, lines).get("wholeWitnessesExposed")
            if witness is not None:
                exposures[a].append(witness)
            sizes[a].append(v["tokens"])
    report = {
        "panel": panel,
        "questions": len(full),
        "verifiedCompactSourceAnchors": labels,
        "verifiedAtomicSourceSlices": sum(len(q["compact"]["sources"]) for q in full.values()),
        "packets": {
            a: abbr(dict(meanTokens=mean(t), keyedComplete=sum(exposures[a]), keyedQuestions=len(exposures[a])))
            for a, t in sizes.items()
        },
    }
    if not graded:
        return report
    stats = study.read(study.root_for(panel) / "reader-stats.json")
    report["corpus"] = {
        "documents": len(lines),
        "whitespaceDelimitedWords": sum(len(" ".join(ls).split()) for ls in lines.values()),
        "sourceBytes": sum((fixture / "corpus" / d).stat().st_size for d in known),
        **{k: stats[k] for k in ("flatPassages", "structuralUnits", "sections")},
    }
    report["sourceTokenDecomposition"] = {
        "fullStructuralPacket": round(mean(r["structure"]["tokens"] for r in full.values()), 2),
        "tenUnitsWithOriginalLabels": round(
            mean(r["compact"]["tokensBeforeCompactingLocations"] for r in raw_c.values()), 2
        ),
        "tenUnitsWithScopedLabels": round(mean(r["compact"]["tokens"] for r in raw_c.values()), 2),
    }
    data = defaultdict(dict)
    for dest, qs in [(base, full), (matched, fixed)]:
        aa = {(v["tier"], v["id"], v["arm"]): v for v in study.read(dest / "answers.json")}
        for review in study.read(dest / "reviews.json")["rows"]:
            tier, qid, arm = review["tier"], review["id"], review["arm"]
            ans = aa[tier, qid, arm]
            v = (raw_c[qid] if arm == "compact" or arm.endswith("_matched") else raw[qid])[arm]
            if arm in data[tier, qid]:
                assert (
                    ans["thread"] == data[tier, qid][arm]["thread"]
                    and review["caseId"] == data[tier, qid][arm]["caseId"]
                )
                continue
            data[tier, qid][arm] = {
                **ans,
                **review,
                "genre": gold[qid]["genre"],
                "packetTokens": qs[qid][arm]["tokens"],
                "retrievalMs": v["retrievalMs"],
            }
    assert all(len(p) == 7 for p in data.values())
    clusters = {qid: qid for qid in full}
    if panel == "external-a":
        provenance = study.read(fixture / "provenance.json")["files"]
        for qid in full:
            docs = [
                doc for doc, v in provenance.items() if gold[qid]["question"].startswith("Source: " + v["title"] + ". ")
            ]
            assert len(docs) == 1
            clusters[qid] = docs[0]

    def subset(dataset):
        arms = next(iter(dataset.values()))
        result = {"metrics": {}, "paired": {}, "byFamilyAndTier": {}}
        for k in arms:
            for tier in study.native.MODELS:
                eligible = [v[k] for (t, _), v in dataset.items() if t == tier]
                result["metrics"][k + "-" + tier] = metrics(eligible)
                for genre in sorted({v["genre"] for v in eligible}):
                    rs = [v for v in eligible if v["genre"] == genre]
                    result["byFamilyAndTier"][k + "-" + tier + "-" + genre] = {
                        "n": len(rs),
                        "supported": sum(v["supported"] for v in rs),
                    }
            if k != "compact":
                result["paired"]["compact vs " + k] = analysis.paired(dataset, k, "compact", clusters)
        return result

    report["answers"] = subset(data)
    changes = []
    for (tier, qid), arms in data.items():
        before, after = arms["structure"], arms["compact"]
        if before["supported"] == after["supported"]:
            continue
        q = gold[qid]
        changes.append(
            dict(
                tier=tier,
                id=qid,
                question=q["question"],
                genre=q["genre"],
                oldSupported=before["supported"],
                compactSupported=after["supported"],
                compactCorrect=after["correct"],
                oldExactWitness=analysis.packet_result(q, full[qid]["structure"], lines).get("wholeWitnessesExposed"),
                compactExactWitness=analysis.packet_result(q, full[qid]["compact"], lines).get("wholeWitnessesExposed"),
                compactReason=after["reason"],
                oldReason=before["reason"],
            )
        )
    report["changedVersusFullStructure"] = changes
    physical = {}
    for dest in (base, matched):
        reviews = study.read(dest / "reviews.json")
        for role in ("answer", "review"):
            paths = list((dest / "sessions" / role).rglob("receipt.json"))
            counts = Counter()
            for path in paths:
                counts.update(study.read(path)["usage"])
            physical[dest.name + "-" + role] = dict(physicalSessions=len(paths), usage=dict(counts))
        physical[dest.name + "-grading"] = {k: reviews[k] for k in ("uniqueCases", "reusedCases", "adjudicatedCases")}
    report["newTrialOverhead"] = physical
    if panel == "external-a":
        invalid = {
            r["id"]
            for r in study.read(study.TRIAL / "public_panel/audit-a.json")["rows"]
            if r["classification"] != "valid"
        }
        report["independentGovernmentKeySensitivity"] = {
            "excluded": sorted(invalid),
            **subset({k: v for k, v in data.items() if k[1] not in invalid}),
        }
    report["sealDigests"] = {d.name: study.filehash(d / "freeze.json") for d in (base, matched)}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("primary", "external-a"))
    parser.add_argument("--graded", action="store_true")
    options = parser.parse_args()
    report = audit(options.panel, options.graded)
    stage = study.root_for("compact-" + options.panel)
    path = stage / ("compact-comparison.json" if options.graded else "compact-exposure.json")
    study.write_once(path, report)
    print(path)
    print(report["packets"])
