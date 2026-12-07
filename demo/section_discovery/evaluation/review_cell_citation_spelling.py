"""Blindly re-review only answers whose original evidence changes with exact issued-ID recognition."""

import argparse
import copy
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run_cell_citation_transfer as base
from quota_cli import digest, encode, load, save
from run_pilot import GRADE_SCHEMA, JUDGES, adjudication_flags, whole_pass

from fli_demo.cell_citation_lookup import issued_cell_spans

OUTPUT = base.ROOT / "records/local-context-cell-citation-transfer-spelling-20261204.json"


def recovered_sources(trial, primary):
    key = trial["id"]
    proofs = primary["resolutions"][key] if trial["method"] == "combined" else {}
    text = trial["answer"]
    spans = []
    normalized = text
    for start, end, tag in reversed(list(issued_cell_spans(text, proofs))):
        if start and text[start - 1 : end + 1] == tag:
            continue
        literal = text[start:end]
        assert tag == "[" + literal + "]" and tag in proofs
        normalized = normalized[:start] + tag + normalized[end:]
        spans.append({"start": start, "end": end, "literal": literal, "canonicalCitation": tag})
    if not spans:
        return None
    spans.reverse()
    packet = primary["packets"][trial["method"]][key]
    anonymous, citations, invalid = base.cited_sources(normalized, packet, proofs)
    for c in citations.values():
        changed = [x for x in spans if x["canonicalCitation"] == c["locator"]]
        if changed and c["evidence"]:
            c["canonicalCitation"] = c["locator"]
            c["locator"] = changed[0]["literal"]
    left = [v["evidence"] for v in trial["citations"].values()]
    right = [v["evidence"] for v in citations.values()]
    if left == right and invalid == trial["invalidCitations"]:
        return None
    return {"maskedAnswer": anonymous, "citations": citations, "invalidCitations": invalid, "recoveredSpans": spans}


def plan(primary):
    changed = []
    for trial in primary["trials"]:
        revised = recovered_sources(trial, primary)
        if revised:
            changed.append({"job": [trial["model"], trial["method"], trial["id"]], **revised})
    random.Random(120406).shuffle(changed)
    sources = [Path(__file__), base.ROOT / "src/fli_demo/cell_citation_lookup.py", Path(base.__file__)]
    return {
        "answerRecordSHA256": base.sha(primary["trials"]),
        "primaryFreezeSHA256": primary["freezeSHA256"],
        "files": {str(p.relative_to(base.ROOT)): digest(p.read_bytes()) for p in sources},
        "affected": changed,
        "reviewPrompt": base.REVIEW,
        "judgeSchema": GRADE_SCHEMA,
        "roles": list(JUDGES),
    }


def review(work, change, original, facts, live):
    gold = facts[original["id"]]
    case = {
        "question": gold["question"],
        "requiredFacts": [{"id": c["id"], "fact": c["fact"]} for c in gold["claims"]],
        "answer": change["maskedAnswer"],
        "citedSources": {k: v["evidence"] for k, v in change["citations"].items()},
    }
    grades = []
    judges = []
    for i, role in enumerate(JUDGES):
        if i == 2 and adjudication_flags(grades[0]) == adjudication_flags(grades[1]):
            break
        prompt = role + "\n" + base.REVIEW + "\n" + encode(case)
        folder = work / "spelling" / "-".join(change["job"]) / f"judge-{i + 1}"
        raw, receipt = base.response(work, folder, prompt, GRADE_SCHEMA, base.JUDGE, live)
        grade = copy.deepcopy(raw)
        assert sorted(c["id"] for c in grade["claims"]) == sorted(c["id"] for c in gold["claims"])
        for c in grade["claims"]:
            c["citations"] = [x.strip().strip("[]") for x in c["citations"]]
            labels = c["citations"]
            if c["supported"] and (
                not labels
                or any(k not in change["citations"] or not change["citations"][k]["evidence"] for k in labels)
            ):
                c["supported"] = False
                c["reason"] += " [No valid attached source label returned by reviewer.]"
        grades.append(grade)
        judges.append({"grade": grade, "receipt": receipt})
    final = grades[-1] if len(grades) == 3 else grades[0]
    return {
        **original,
        **{k: v for k, v in change.items() if k != "job"},
        "primaryGrade": original.get("grade"),
        "grade": final,
        "judges": judges,
        "pass": whole_pass(final) and not change["invalidCitations"],
        "factuallyCorrect": all(c["correct"] for c in final["claims"]) and not final["materialExtra"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "grade", "publish", "replay"])
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--expect-freeze")
    a = p.parse_args()
    work = a.work.resolve()
    inputs = load(work / "freeze.json")
    assert inputs["files"] == base.signatures()
    answer_rows = [base.gather(work, inputs, job, {}, "answers") for job in inputs["schedule"]]
    primary = {**inputs, "trials": answer_rows, "freezeSHA256": base.sha(inputs)}
    frozen = plan(primary)
    if a.stage in ("publish", "replay"):
        primary = load(base.OUTPUT)
        assert primary["freezeSHA256"] == base.sha(inputs)
        assert all(all(t[k] == v for k, v in x.items()) for t, x in zip(primary["trials"], answer_rows, strict=True))
    path = work / "spelling" / "freeze.json"
    if not path.exists() and a.stage == "freeze":
        save(path, frozen)
    assert load(path) == frozen
    print("sensitivity", base.sha(frozen), len(frozen["affected"]), "changed", flush=True)
    if a.stage == "freeze":
        return
    if a.stage == "grade":
        assert a.expect_freeze == base.sha(frozen)
        base.install_gate(work)
        base.qc.MODEL = base.JUDGE
    jobs = {tuple(t[k] for k in ("model", "method", "id")): t for t in primary["trials"]}
    facts = {g["id"]: g for g in load(base.STUDY / "evaluation/gold.json")}

    def score(change):
        result = review(work, change, jobs[tuple(change["job"])], facts, a.stage == "grade")
        if a.stage == "grade":
            print("reviewed", *change["job"], flush=True)
        return result

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        trials = list(pool.map(score, frozen["affected"]))
    receipts = [j["receipt"] for t in trials for j in t["judges"]]
    threads = {r["thread"] for r in receipts}
    previous = {
        r["thread"] for t in primary["trials"] for r in [t["receipt"], *[j["receipt"] for j in t.get("judges", [])]]
    }
    assert len(threads) == len(receipts) and not (threads & previous)
    summary = {
        "primarySHA256": base.sha(primary),
        "answerRecordSHA256": frozen["answerRecordSHA256"],
        "sensitivityFreezeSHA256": base.sha(frozen),
        "files": frozen["files"],
        "trials": trials,
        "reviewSessions": len(receipts),
    }
    if a.stage == "publish":
        save(OUTPUT, summary)
    elif a.stage == "replay":
        assert load(OUTPUT) == summary
    print(a.stage, len(trials), "verified", flush=True)


if __name__ == "__main__":
    main()
