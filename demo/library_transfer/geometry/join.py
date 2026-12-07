"""After the source-only seal, pair verified grades or mark their stage missing/incomplete."""

import json
import os
import subprocess
import sys
from collections import defaultdict
from statistics import mean, median

import numpy as np

from .census import BASE, HERE, OUT, read, save, sha

WORK = HERE.parents[2]
STATIC = {
    "Primary": "primary",
    "Authored-unscoped": "unscoped",
    "Published-A": "external-a",
    "Published-B": "external-b-scoped",
    "Published-C": "external-c-scoped",
    "U1": "u1-base",
    "U2": "u2-base",
    "MTRAG-A": "conversation-a",
    "MTRAG-B": "conversation-b",
}
BUNDLES = {
    "Primary": "bundle-dev",
    "Authored-unscoped": "bundle-unscoped",
    "Published-A": "external-a-bundle",
    "Published-B": "bundle-scoped-b",
    "Published-C": "bundle-scoped-c",
}
RAW = {
    "Primary": "raw-primary",
    "Authored-unscoped": "raw-unscoped",
    "Published-B": "raw-external-b-scoped",
    "Published-C": "raw-external-c-scoped",
    "U1": "u1-base",
    "U2": "u2-base",
}


def comparisons():
    c = []

    def add(panel, a, arm, b, vs, mode):
        c.append(dict(panel=panel, stage=a, arm=arm, baselineStage=b, baseline=vs, mode=mode))

    def three(panel, stage, arm, mode):
        for vs in ("flat", "nearby"):
            add(panel, stage, arm, stage, vs, mode)

    for p, s in STATIC.items():
        three(p, s, "structure", "ordinary one-shot")
    three("Published-A", "scoped-a", "structure", "named-file one-shot")
    for p, s in BUNDLES.items():
        three(p, s, "bundle900", "source-grouped one-shot")
    three("U1", "u1-bundle", "bundle900", "source-grouped one-shot")
    for p, s in RAW.items():
        add(p, STATIC[p], "structure", s, "raw425_neighbor", "structure vs strong raw")
        if p in BUNDLES:
            add(p, BUNDLES[p], "bundle900", s, "raw425_neighbor", "source groups vs strong raw")
        for vs in ("flat", "nearby"):
            add(p, s, "raw425_neighbor", STATIC[p], vs, "strong raw vs ordinary")
    for p in ["U1", "U2"]:
        s = "raw-" + p.lower()
        add(p, s, "structure", s, "raw425_neighbor", "same-run structure vs strong raw")
        for vs in ("flat", "nearby"):
            add(p, s, "raw425_neighbor", STATIC[p], vs, "raw study vs ordinary")
    for p in ["MTRAG-A", "MTRAG-B"]:
        add(p, STATIC[p], "structure", STATIC[p], "publisher", "structure vs publisher retrieval")
    current = {
        "Primary": "primary",
        "Authored-unscoped": "unscoped",
        "Published-C": "scope-c",
        "U1": "u1",
        "U2": "u2",
    }
    for p, label in current.items():
        s = "current-v1-" + label
        for old in ["currentV1", "currentV1Nearby"]:
            for arm in ["flat", "structure"]:
                add(p, s, arm, s, old, "same-run current project chunker")
            add(p, STATIC[p], "nearby", s, old, "nearby vs current project chunker")
            if p in BUNDLES:
                add(p, BUNDLES[p], "bundle900", s, old, "source groups vs current project chunker")
            if p in RAW:
                add(p, RAW[p], "raw425_neighbor", s, old, "strong raw vs current project chunker")
    for p, label in {"Published-B": "scope-b", "Published-C": "scope-c", "U1": "u1", "U2": "u2"}.items():
        s = "current-size-" + label
        add(p, s, "current425Near", s, "current500Near", "existing chunk-size confirmation")
        for arm in ("current425Near", "current500Near"):
            for vs in ("flat", "nearby"):
                add(p, s, arm, STATIC[p], vs, "existing chunks vs ordinary controls")
    for p in "AB":
        stage = "hotpot-" + p.lower()
        three("Hotpot-" + p, stage, "linked", "cross-document one-shot")
        stage = "scan-" + p.lower()
        three("Scan-" + p, stage, "layout900", "physical layout")
        add("Scan-" + p, stage, "layout900", stage + "-serial", "serial900", "physical vs serialized OCR")
        stage = "longform-" + p.lower() + "-alt"
        three("Longform-" + p, stage, "structure", "long-form one-shot")
    for p in "BC":
        three("Published-" + p, "interactive-" + p.lower(), "structure", "named-file interactive")
    three("Hotpot-B", "interactive-hotpot-b", "linked", "cross-document interactive")
    for panel, stage in [
        ("Primary", "interactive-bundle-dev"),
        ("Authored-unscoped", "interactive-bundle-unscoped"),
        ("Published-B", "interactive-bundle-b"),
        ("Published-C", "interactive-bundle-c"),
    ]:
        three(panel, stage, "bundle900", "source grouping interactive")
    return c


def replay_command(s, action):
    args = [sys.executable]
    if s in ("raw-u1", "raw-u2") and action == "verify-answers":
        return args + ["-m", "demo.library_transfer.geometry.replay_aliases", s]
    if s.startswith("conversation-"):
        return args + [
            "-m",
            "demo.library_transfer.conversation.trial",
            action,
            "--panel",
            s[-1].upper(),
            "--workers",
            "4",
        ]
    if s.startswith("scan-"):
        return args + ["-m", "demo.library_transfer.page_layout.trial", action, "--stage", s, "--workers", "4"]
    if s.startswith("interactive-"):
        frozen = read(BASE / s / "design.json")["files"]
        if "demo/library_transfer/eval/bundle_confirm.py" in frozen:
            runner = "bundle_confirm"
        else:
            runner = (
                "bundle_interactive" if "bundle" in s else "link_interactive" if "hotpot" in s else "scoped_interactive"
            )
        return args + [
            str(WORK / "demo/library_transfer/eval" / (runner + ".py")),
            action,
            "--stage",
            s,
            "--workers",
            "4",
        ]
    return args + ["-m", "demo.library_transfer.eval.study", action, "--stage", s, "--workers", "4"]


def verify_stage(s):
    root = BASE if s == "primary" else BASE / s
    needed = ("design.json", "freeze.json", "packets.json", "answers.json", "reviews.json")
    if not root.exists():
        return dict(status="no such stage"), None
    absent = [k for k in needed if not (root / k).exists()]
    if absent:
        return dict(status="not fully scored", missing=absent), None
    d = read(root / "design.json")
    review = read(root / "reviews.json")
    aa = read(root / "answers.json")
    qs = {z["id"]: z for z in read(root / "packets.json")}
    expected = {(t, q, a) for t in d["models"] for q in qs for a in d["arms"]}

    def key(r):
        return r["tier"], r["id"], r["arm"]

    answers = {key(z): z for z in aa}
    grades = {key(z): z for z in review["rows"]}
    assert len(answers) == len(aa) == len(grades) == len(review["rows"]) == len(expected)
    assert answers.keys() == grades.keys() == expected and review["answersSHA256"] == sha(
        (root / "answers.json").read_bytes()
    )
    # The source study reconstructs and verifies each hash, native answer and blinded grade.
    result = {
        "status": "verified",
        "n": len(qs),
        "nativeAnswers": len(aa),
        "arms": d["arms"],
        "fixture": d["fixture"],
        "answersSHA256": review["answersSHA256"],
        "reviewsSHA256": sha((root / "reviews.json").read_bytes()),
    }
    signature = sha(json.dumps([s, result], sort_keys=True).encode())
    checkpoint = OUT / "replay-cache" / (signature + ".json")
    if not checkpoint.exists():
        logs = []
        for a in ("verify-answers", "verify-grades"):
            env = {**os.environ, "PYTHONPATH": str(WORK) + os.pathsep + os.environ.get("PYTHONPATH", "")}
            z = subprocess.run(replay_command(s, a), cwd=WORK, env=env, capture_output=True, text=True)
            logs.append(dict(action=a, exitcode=z.returncode, log=(z.stdout + z.stderr)[-1250:]))
            if z.returncode:
                return {**result, "status": "verification failed", "checks": logs}, None
        save(checkpoint, dict(stage=s, signature=signature, checks=logs))
    result["verificationReceipt"] = checkpoint.name
    return result, dict(
        answers=answers,
        grades=grades,
        qs={k: v["question"] for k, v in qs.items()},
        arms=d["arms"],
        cap=d["cap"],
        fixture=d["fixture"],
    )


def intervals(records):
    groups = defaultdict(list)
    for z in records:
        groups[z["cluster"]].append(z["delta"])
    if len(groups) < 5:
        return None
    vectors = list(groups.values())
    sums = np.array([sum(v) for v in vectors])
    n = np.array([len(v) for v in vectors])
    rng = np.random.default_rng(20261206)
    rep = rng.integers(0, len(vectors), size=(4000, len(vectors)))
    return [round(float(a), 2) for a in np.percentile(100 * sums[rep].sum(axis=1) / n[rep].sum(axis=1), [2.5, 97.5])]


def metric(records):
    return dict(
        n=len(records),
        clusters=len({r["cluster"] for r in records}),
        candidateSupported=sum(z["yes"] for z in records),
        baselineSupported=sum(z["base"] for z in records),
        wins=sum(z["delta"] == 1 for z in records),
        losses=sum(z["delta"] == -1 for z in records),
        deltaPP=round(100 * mean(z["delta"] for z in records), 2),
        clusterInterval=intervals(records),
        meanNativeTokenDifference=round(mean(z["tokens"] for z in records), 1),
        meanOptionalCallDifference=round(mean(z["calls"] for z in records), 2),
        medianPairedEpisodeMsDifference=round(median(z["ms"] for z in records), 1),
    )


def run():
    seal = read(OUT / "source-lock.json")
    signature = sha(json.dumps([seal["files"], seal["sourceFiles"]], sort_keys=True, separators=(",", ":")).encode())
    assert signature == seal["sha256"]
    for n, h in seal["sourceFiles"].items():
        assert sha((WORK / n).read_bytes()) == h, (n, "underlying source changed")
    for n, h in seal["files"].items():
        p = (HERE / n.removeprefix("generator/")) if n.startswith("generator/") else OUT / n
        assert sha(p.read_bytes()) == h, (n, "source-only lock changed")
    geo = {(r["panel"], r["id"]): r for r in read(OUT / "rows.json")}
    for s in read(OUT / "scan-rows.json"):
        geo[s["panel"], s["id"]] = dict(
            geometry=s["remainingOCRGeometry"],
            cluster=s["panel"] + "/" + s["sourceDocument"],
            relationship=s["relationship"],
            sharesAuthoredSource=False,
        )
    plans = comparisons()
    stages = sorted({s[k] for s in plans for k in ("stage", "baselineStage")})
    statuses = {}
    data = {}
    for name in stages:
        status, rows = verify_stage(name)
        statuses[name] = status
        if rows:
            data[name] = rows
        print(name, status["status"], flush=True)
    results = []
    for config in plans:
        p = config["panel"]
        cs, bs = config["stage"], config["baselineStage"]
        if cs not in data or bs not in data:
            results.append({**config, "status": "stage pending or unverified"})
            continue
        c, b = data[cs], data[bs]
        arm, vs = config["arm"], config["baseline"]
        if arm not in c["arms"] or vs not in b["arms"]:
            results.append({**config, "status": "arm missing"})
            continue
        # Require the same whole panel, question wording, fixture and source token cap.
        cohort = {qid for panel, qid in geo if panel == p}
        if set(c["qs"]) != cohort or c["qs"] != b["qs"] or c["fixture"] != b["fixture"] or c["cap"] != b["cap"]:
            results.append(
                {
                    **config,
                    "status": "matched full cohort unavailable",
                    "available": [len(c["qs"]), len(b["qs"])],
                    "original": len(cohort),
                }
            )
            continue
        for t in sorted({k[0] for k in c["answers"]}):
            packed = defaultdict(list)
            for q in sorted(cohort):
                key = t, q, arm
                other = t, q, vs
                ca, ba = c["answers"][key], b["answers"][other]
                cg, bg = c["grades"][key], b["grades"][other]
                info = geo[p, q]
                g = info["geometry"]

                def toks(z):
                    return z["usage"]["input_tokens"] + z["usage"]["output_tokens"]

                result = dict(
                    id=q,
                    yes=cg["supported"],
                    base=bg["supported"],
                    delta=int(cg["supported"]) - int(bg["supported"]),
                    tokens=toks(ca) - toks(ba),
                    calls=ca.get("followupCalls", 0) - ba.get("followupCalls", 0),
                    ms=ca["elapsedMs"] - ba["elapsedMs"],
                    cluster=info["cluster"],
                )
                packed["all", "all"].append(result)
                packed["geometry", g].append(result)
                if g in ("separated_within_document", "multiple_documents"):
                    packed["opportunity", "dispersed"].append(result)
                if g in ("fits_190", "fits_425_only"):
                    packed["opportunity", "within_425"].append(result)
                if "relationship" in info:
                    packed["physical", info["relationship"]].append(result)
                if p in ("U1", "U2") and not info["sharesAuthoredSource"]:
                    packed["sensitivity", "no_shared_authored_file"].append(result)
            results.extend(
                {
                    **config,
                    "tier": t,
                    "dimension": dimension,
                    "level": level,
                    "status": "complete",
                    **metric(rr),
                    "winsById": [r["id"] for r in rr if r["delta"] == 1],
                    "lossesById": [r["id"] for r in rr if r["delta"] == -1],
                }
                for (dimension, level), rr in packed.items()
            )
    summary = dict(sourceLockSHA256=seal["sha256"], stages=statuses, results=results)
    signature = sha(json.dumps(summary, sort_keys=True, separators=(",", ":")).encode())
    save(OUT / "outcome-snapshots" / (signature + ".json"), summary)
    p = OUT / "outcome-latest.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(summary, indent=2) + "\n")
    tmp.replace(p)
    print("Outcome snapshot", signature, "complete detailed rows", sum(z["status"] == "complete" for z in results))


if __name__ == "__main__":
    run()
