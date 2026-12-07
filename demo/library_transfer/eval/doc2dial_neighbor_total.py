"""Join native policy trials by original file, retaining every paired answer and source-validity sensitivity."""

import argparse
from collections import defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import doc2dial_native as original
from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import study

DEST = study.root_for("doc2dial-neighbor-transfer")


def independent(label, source):
    path = source / (
        "independent-source-audit/public-wording-and-key.json"
        if label == "original"
        else "independent-source-audit.json"
    )
    rows = study.read(path)["rows"]
    return path, {
        r["id"]: (
            r.get("wordingScope", r.get("scope")),
            r.get("classification", r.get("sufficiency", {}).get("publishedMarkAndReply")),
        )
        for r in rows
    }


def stats(rows):
    us = [r["usage"] for r in rows]
    secs = [r["elapsedMs"] / 1000 for r in rows]
    full = [u["input_tokens"] + u["output_tokens"] for u in us]
    return dict(
        n=len(rows),
        supported=sum(r["supported"] for r in rows),
        correct=sum(r["correct"] for r in rows),
        meanSourceTokens=mean(r["sourceTokens"] for r in rows),
        meanInputTokens=mean(u["input_tokens"] for u in us),
        meanUncachedInputTokens=mean(u["input_tokens"] - u["cached_input_tokens"] for u in us),
        meanOutputTokens=mean(u["output_tokens"] for u in us),
        meanFullTokens=mean(full),
        medianFullTokens=median(full),
        meanSeconds=mean(secs),
        p50p95Seconds=np.quantile(secs, [0.5, 0.95]).tolist(),
    )


def summarize(label):
    labels = [label] if label in trial.STAGES else list(trial.STAGES)
    groups = defaultdict(set)
    rows = defaultdict(dict)
    origins, genres, inputs, sessions = {}, {}, {}, {}
    for use in labels:
        dest = trial.STAGES[use]
        data = trial.SOURCES[use]
        design, qids = study.verify_seal(dest)
        assert design["arms"] == trial.ARMS
        freeze = study.read(dest / "freeze.json")
        assert study.filehash(dest / "panels.json") == freeze["panelsSHA256"]
        panels = study.read(dest / "panels.json")
        gold = {q["id"]: q for q in study.read(dest / "fixture/gold.json")}
        first = {r["id"]: r["classification"] for r in study.read(data / "literal-reference-audit.json")["rows"]}
        indep_path, second = independent(use, data)
        metadata = {p: study.read(data / p / "files.json") for p in "AB"}
        assert set(panels) == gold.keys() == qids.keys() == first.keys() == second.keys()
        answers = {(r["id"], r["tier"], r["arm"]): r for r in study.read(dest / "answers.json")}
        reviews = study.read(dest / "reviews.json")
        assert reviews["answersSHA256"] == study.filehash(dest / "answers.json")
        inputs[use] = {
            n: study.filehash(dest / n) for n in ("freeze.json", "answers.json", "reviews.json", "quota-guard.json")
        }
        inputs[use]["independentAudit"] = study.filehash(indep_path)
        inputs[use]["firstAudit"] = study.filehash(data / "literal-reference-audit.json")
        meter = study.read(dest / "quota-guard.json")
        reused_answers = sum(bool(r.get("reusedFrom")) for r in answers.values())
        sessions[use] = dict(
            nativeAnswers=len(answers),
            reusedVerifiedAnswers=reused_answers,
            newNativeAnswers=len(answers) - reused_answers,
            freshReviewSessions=len(reviews["reviews"]),
            reusedReviewCards=reviews["reusedCases"],
            adjudicatedCards=reviews["adjudicatedCases"],
            physicalProviderAttempts=meter["providerAttemptReceipts"],
            guardCount=meter["guardObservations"],
            cutoffPercent=meter["cutoffPercent"],
            lastPrimaryUsagePercent=meter["last"]["primary"]["usedPercent"],
        )
        for g in reviews["rows"]:
            i, t, a = g["id"], g["tier"], g["arm"]
            case = (t, i)
            q = gold[i]
            agency, panel = q["genre"], panels[i]
            genres[i] = agency
            origins[i] = metadata[panel][q["sourceDocument"]]["bodySHA256"]
            physical = answers[i, t, a]
            evidence = qids[i][a]
            assert physical["promptSHA256"] == study.qc.digest(
                study.native.prompt(q["question"], evidence["text"]).encode()
            )
            assert a not in rows[case]
            rows[case][a] = {**physical, **g, "genre": agency, "followupCalls": 0, "sourceTokens": evidence["tokens"]}
            sc, valid = second[i]
            selected = ["all", use, f"{use}/{panel}", f"{use}/tier/{t}", f"agency/{agency}", f"tier/{t}", f"scope/{sc}"]
            selected.extend([f"{use}/scope/{sc}", f"{use}/{panel}/{t}"])
            if first[i] == "usable":
                selected.extend(["valid/first-audit", f"{use}/valid/first-audit"])
            if valid in ("sufficient", "usable"):
                selected.append(f"{use}/valid/independent-audit")
            for name in selected:
                groups[name].add(case)
    assert len(set(origins.values())) == len(origins) == 32 * len(labels)
    assert len(rows) == len(origins) * len(study.native.MODELS) and all(
        set(v) == set(trial.ARMS) for v in rows.values()
    )
    adjacency = study.read(DEST / "cross-file-boilerplate.json")["orderedPairs"]
    connected = dict(origins)
    shared_ids = set()
    for rel in adjacency:
        a, b = rel["source"]["question"], rel["destination"]["question"]
        if a not in origins or b not in origins:
            continue
        assert genres[a] == genres[b]
        # Connected-component union also supports future related article pairs.
        old, new = connected[a], connected[b]
        connected = {key: new if value == old else value for key, value in connected.items()}
        shared_ids.update((a, b))
    if shared_ids:
        groups["sensitivity/exclude-related-articles"] = {key for key in rows if key[1] not in shared_ids}
        groups["sensitivity/new-exclude-related-articles"] = {key for key in groups["new"] if key[1] not in shared_ids}
    report = {}
    for name, pairs in sorted(groups.items()):
        cohort = {k: rows[k] for k in sorted(pairs)}
        arms = {a: stats([r[a] for r in cohort.values()]) for a in trial.ARMS}
        gains = {}
        for arm in trial.ARMS:
            if arm == original.TREATMENT:
                continue
            pair = paired(cohort, arm, original.TREATMENT, origins)
            if name in ("all", "original", "new"):
                if shared_ids:
                    pair["clusterRelatedArticlesTogether"] = paired(cohort, arm, original.TREATMENT, connected)
                pair["resources"] = original.estimate(cohort, origins, genres, original.TREATMENT, arm)
            gains[arm] = pair
        report[name] = dict(arms=arms, sectionsComparedWith=gains)
    result = dict(
        version=1,
        inputs=inputs,
        studySessions=sessions,
        setting="Same single opening at 300 rendered source tokens, same library, instructions and output schema, "
        "two independent answer models. Two blinded source-aware reviewers and third-adjudicator disagreement. "
        "Answer latency excludes opening. Earlier original controls were reused exactly, so timing there is "
        "sensitive to collection time and shared hosts. New-agency sessions used balanced physical acquisition.",
        method="All original articles and first published questions retained. Percentile intervals use 10,000 "
        "paired bootstrap draws by unique original file, within agency, with both model answers kept together. "
        "Initial cohort conditions differ from the new agencies in target population and official dialogue split. "
        "Independent audit covers all scope labels and reviews the original marked support for a prespecified 8/32 "
        "initial SSA/VA references and all 32 DMV/FSA references. Scope strata and support checks are secondary.",
        sourceHashes=origins,
        relatedSourceQuestionIds=sorted(shared_ids),
        crossFileAuditSHA256=study.filehash(DEST / "cross-file-boilerplate.json"),
        sourceScopeCounts={k: len(v) // 2 for k, v in groups.items() if k.startswith("scope/")},
        cohorts=report,
    )
    study.write_once(DEST / ("native-results.json" if label == "all" else f"native-{label}.json"), result)
    print(label, {a: v["supported"] for a, v in report["all"]["arms"].items()}, flush=True)
    for a in trial.ARMS[:-1]:
        v = report["all"]["sectionsComparedWith"][a]
        print(a, v["gainPP"], v["pairedClusterBootstrap95PP"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cohort", choices=[*trial.STAGES, "all"], default="all", nargs="?")
    summarize(p.parse_args().cohort)
