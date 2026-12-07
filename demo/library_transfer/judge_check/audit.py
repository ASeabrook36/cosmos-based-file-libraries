"""Independently rescore a direction-blind hash sample with a different available judge model."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

MODEL = "gpt-6.2-astra"
ARM = {
    "bundle-dev": ("flat", "nearby", "bundle900"),
    "interactive-c": ("flat", "nearby", "structure"),
    "unscoped": ("flat", "nearby", "structure"),
    "hotpot-a": ("flat", "nearby", "linked"),
    "hotpot-b": ("flat", "nearby", "linked"),
    "current-size-u1": ("current500Near", "current425Near"),
    "current-size-u2": ("current500Near", "current425Near"),
}


def select(rows):
    groups = defaultdict(list)
    for i, r in rows.items():
        groups[r["genre"]].append(i)
    ordered = [
        sorted(ids, key=lambda s: study.qc.digest(("source-examiner-sample-v1/" + s).encode()))
        for _, ids in sorted(groups.items())
    ]
    return [v[j] for j in range(12) for v in ordered if j < len(v)][:12]


def run(stage, live, join):
    out = study.root_for(stage)
    target = study.RECORDS / "judge-check" / stage
    target.mkdir(exist_ok=True, parents=True)
    d, rows = study.verify_seal(out)
    sel = select(rows)
    design = dict(
        implementation=study.filehash(Path(__file__)),
        protocol=study.filehash(Path(__file__).with_name("protocol.md")),
        originalSeal=study.filehash(out / "freeze.json"),
        selected=sel,
        arms=list(ARM[stage]),
        model=MODEL,
    )
    study.write_once(target / "design.json", design)
    if not (out / "answers.json").exists() or not live and not join:
        return
    answers = study.read(out / "answers.json")
    gold = {q["id"]: q for q in study.read(study.ROOT / d["fixture"] / "gold.json")}
    source, key, grouped = {}, {}, defaultdict(set)
    for a in answers:
        qid = a["id"]
        arm = a["arm"]
        if qid not in sel or arm not in ARM[stage]:
            continue
        q = gold[qid]
        evidence = rows[qid][arm]["text"]
        if stage == "interactive-c":
            evidence = "\n\n".join([evidence] + [call["packet"]["text"] for call in a["followups"]])
        payload = dict(
            question=q["question"],
            referenceAnswer=q["answer"],
            facts=[f["text"] for f in q["facts"]],
            evidence=evidence,
            candidateAnswer=a["answer"],
        )
        k = study.common.idhash(payload)[:16]
        source[k] = {"caseId": k, **payload}
        key[a["tier"], qid, arm] = k
        grouped[qid].add(k)
    assert len(key) == len(sel) * len(d["models"]) * len(ARM[stage])

    def one(ids):
        p = study.common.ROLES[0] + "\n" + study.RULES + "\n" + study.qc.encode([source[i] for i in ids])
        path = "review/" + study.common.idhash(ids)[:18]
        rec = study.native.session(path, p, study.common.SCHEMA, MODEL, live)
        result = rec["decision"]["cases"]
        assert sorted(x["caseId"] for x in result) == sorted(ids)
        for x in result:
            assert len(x["facts"]) == len(source[x["caseId"]]["facts"])
        return result

    with patch.multiple(
        study.native, OUT=target, WORK=Path("/private/tmp") / ("fli-library-transfer-judge-" + stage + "-20261206")
    ):
        if live:
            study.native.preflight()
        tasks = study.common.batches(grouped, 0, set(source))
        with ThreadPoolExecutor(2) as pool:
            decisions = {v["caseId"]: v for results in pool.map(one, tasks) for v in results}
    grades = []
    for (t, i, arm), k in sorted(key.items()):
        g = decisions[k]
        ok = (
            all(f["correct"] and f["supported"] for f in g["facts"])
            and not g["extraWrong"]
            and not g["extraUnsupported"]
        )
        grades.append(dict(tier=t, id=i, arm=arm, caseId=k, supported=ok, reason=g["reason"]))
    study.write_once(target / "blind.json", grades)
    if join:
        orig = study.read(out / "reviews.json")
        original = {(r["tier"], r["id"], r["arm"]): r for r in orig["rows"]}
        cross = defaultdict(Counter)
        diffs = []
        for g in grades:
            old = original[g["tier"], g["id"], g["arm"]]
            assert g["caseId"] == old["caseId"]
            c = cross[g["arm"]]
            c["n"] += 1
            c["original"] += int(old["supported"])
            c["alternate"] += int(g["supported"])
            c["agree"] += int(g["supported"] == old["supported"])
            if g["supported"] != old["supported"]:
                diffs.append({**g, "originalReason": old["reason"]})
        study.write_once(
            target / "outcomes.json",
            dict(
                summary=dict(cross),
                differences=diffs,
                alternateSHA256=study.filehash(target / "blind.json"),
                originalSHA256=study.filehash(out / "reviews.json"),
            ),
        )
        print(stage, dict(cross), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("seal", "grade", "verify"))
    cli.add_argument("--stage", choices=ARM, required=True)
    args = cli.parse_args()
    run(args.stage, args.action == "grade", args.action == "verify")
