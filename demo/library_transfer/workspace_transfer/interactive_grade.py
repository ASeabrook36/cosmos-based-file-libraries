"""Grade a frozen agent trajectory from the sources it cited and summarize paired costs and support."""

import argparse
import json
import re
from collections import Counter, defaultdict
from contextlib import ExitStack

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import load, sha, wire

from . import offline, offline_grades, typed_eval
from .interactive import RESULT, read_stage
from .reader import CACHE


def passages(row, docs):
    answer = row["answer"] or {}
    named = []
    for raw in answer.get("citations") or []:
        m = offline_grades.HANDLE.fullmatch(str(raw).strip())
        if not m:
            return [], [], False
        if m[1].upper() not in named:
            named.append(m[1].upper())
    original = {s["citation"]: s for s in row["sources"]}
    if not named or any(n not in original for n in named):
        return [], [], False
    blocks = []
    files = []
    for n in named:
        s = original[n]
        d = docs[s["document"]]
        assert d["revision"] == s["revision"]
        if n.startswith("V"):
            tag = "[V1] Verified original-source operation\n"
            material = json.loads(row["visibleText"].split(tag)[-1])
            assert material["receipt"] == sha(wire(s["proof"]))
            excerpt = d["title"] + "\nVerified original-source operation\n" + wire(material)
        else:
            excerpt = d["title"] + "\n" + "\n".join(d["text"][a:b] for a, b in s["spans"])
            if "[" + n + "] " + excerpt not in row["visibleText"]:
                return [], [], False
        blocks.append(excerpt)
        files.append(d["id"])
    return blocks, files, True


def score(stage):
    sample, _, _ = read_stage(stage)
    root = RESULT / stage
    chosen = {p: {r["id"] for r in items[:15]} for p, items in sample["panels"].items()}
    keys = offline_grades.load_keys(stage, chosen)
    by_scenario = {(p, item["id"]): item["scenario"] for p, v in sample["panels"].items() for item in v[:15]}
    cards = {}
    logical = []
    locks = {size: study.read(root / (size + "-complete.json")) for size in offline.MODELS}
    for panel in chosen:
        docs = {d["id"]: d for d in load(CACHE / "local-index-v1" / panel / "documents.json.gz")}
        inputs = "worksurface-transfer-input" if stage == "strict" else "worksurface-input"
        manifest = {f["source_id"]: f for f in study.read(study.RECORDS / inputs / (panel + ".json"))["files"]}
        for qid in sorted(chosen[panel]):
            for tier in offline.MODELS:
                for arm in ("read", "source"):
                    label = wire([panel, qid, arm])
                    path = root / tier / (sha(label) + ".json.gz")
                    assert study.filehash(path) == locks[tier]["cases"][label]
                    r = load(path)
                    spans, files, valid = passages(r, docs)
                    ans = r["answer"] or {}
                    calc = next((s for s in r["sources"] if s["citation"] == "V1"), None)
                    native = None
                    if calc:
                        value = json.loads(r["visibleText"].rsplit("[V1] Verified original-source operation\n", 1)[1])
                        native = typed_eval.check(
                            panel,
                            dict(proof=calc["proof"], sourceIds=[calc["document"]], answer=value["result"]),
                            manifest,
                        )
                    ref = keys[qid]
                    card = dict(
                        question=ref["question"],
                        reference=ref["referenceAnswer"],
                        candidate=re.sub(r"\[(?:S|V)\d+\]", "(cited excerpt)", ans.get("answer") or ""),
                        citedExcerpts=spans,
                    )
                    uid = sha(wire(card))
                    cards[uid] = card
                    logical.append(
                        dict(
                            id=qid,
                            panel=panel,
                            scenario=by_scenario[panel, qid],
                            tier=tier,
                            arm=arm,
                            card=uid,
                            valid=valid,
                            allFiles=ref["allSourceIDsBound"] and set(ref["requiredSourceIDs"]) <= set(files),
                            asserted=ans.get("status") == "answered",
                            action=r["decision"].get("action"),
                            canCompute=any("calculate" in o["actions"] for o in r["offered"]),
                            calculationReplay=native,
                            validAction=r["actionValid"],
                            calls=len(r["calls"]),
                            seconds=r["seconds"],
                            usage=r["usage"],
                            tokens=r["sourceTokens"],
                        )
                    )
    grade_dir = root / "evaluator"
    study.write_once(grade_dir / "cards.json", cards)
    with ExitStack() as stack:
        judge = None
        for k in sorted(cards, key=lambda k: sha("masked-source-evaluation-" + k)):
            path = grade_dir / "judgments" / (k + ".json")
            if not path.is_file():
                if judge is None:
                    judge = stack.enter_context(offline.LocalModel("large"))
                got = judge.run(offline_grades.JUDGE, wire(cards[k]), offline_grades.GRADING, 170)
                study.write_once(path, got)
    for r in logical:
        outcome = study.read(grade_dir / "judgments" / (r["card"] + ".json"))["answer"] or {}
        r.update(
            grounded=r["valid"] and outcome.get("sourceAnswer") == "full",
            error=outcome.get("assertedError") == "yes",
            official=outcome.get("referenceAgreement") == "yes",
        )
        r["supported"] = bool(r["grounded"] and r["allFiles"] and r["asserted"])
    study.write_once(grade_dir / "scored.json", logical)

    def summary(group):
        return dict(
            n=len(group),
            supported=sum(r["supported"] for r in group),
            grounded=sum(r["grounded"] for r in group),
            assertedErrors=sum(r["error"] for r in group),
            official=sum(r["official"] for r in group),
            actions=dict(Counter(r["action"] for r in group)),
            calculationReplay=dict(Counter(r["calculationReplay"]["status"] for r in group if r["calculationReplay"])),
            valid=sum(r["validAction"] for r in group),
            meanInput=float(np.mean([r["usage"]["prompt_tokens"] for r in group])),
            meanOutput=float(np.mean([r["usage"]["completion_tokens"] for r in group])),
            medianSeconds=float(np.median([r["seconds"] for r in group])),
            meanCalls=float(np.mean([r["calls"] for r in group])),
        )

    def uncertainty(group):
        parts = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
        for row in group:
            c = parts[row["panel"]][row["scenario"]]
            i = int(row["arm"] == "source")
            c[i] += row["supported"]
            c[2] += i
        rng = np.random.default_rng(415372)
        sims = np.zeros((10000, 3))
        for g in parts.values():
            arr = np.array(list(g.values()))
            sel = rng.integers(len(arr), size=(10000, len(arr)))
            sims += arr[sel].sum(axis=1)
        return np.quantile(100 * (sims[:, 1] - sims[:, 0]) / sims[:, 2], [0.025, 0.975]).tolist()

    groups = {}
    for label, group in [("all", logical)] + [
        (k, [r for r in logical if k in (r["panel"], r["tier"])]) for k in (*chosen, *offline.MODELS)
    ]:
        groups[label] = {a: summary([r for r in group if r["arm"] == a]) for a in ("read", "source")}
        groups[label]["paired95PP"] = uncertainty(group)
    study.write_once(root / "results.json", groups)
    rows = [
        "# Agent-selected reading operations",
        "",
        "Both open-weight readers received the same initial passages and files. The source-specific menu added "
        "contextual reads and bounded calculations when supported by the original file. A separate blinded local "
        "judge evaluated cited evidence. It belongs to the same model family and is an imperfect assessor.",
        "",
        "| Group | Menu | Supported | Asserted errors | Mean input tokens | Mean output tokens | Median seconds |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for label, values in groups.items():
        for arm in ("read", "source"):
            v = values[arm]
            rows.append(
                f"| {label} | {arm} | {v['supported']}/{v['n']} | {v['assertedErrors']} | "
                f"{v['meanInput']:.0f} | {v['meanOutput']:.0f} | {v['medianSeconds']:.1f} |"
            )
    rows.extend(
        [
            "",
            "[Actions, paired intervals and timing](results.json) · [Grounding per question](evaluator/scored.json)",
            "",
        ]
    )
    (root / "readout.md").write_text("\n".join(rows))
    print(groups["all"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["pilot", "strict"])
    score(parser.parse_args().stage)
