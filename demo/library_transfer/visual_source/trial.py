"""Run identical question and OCR prompts, with independently verified original page attachments."""

import argparse
import hashlib
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.visual_source.native import attachment, runner

RULES = """Answer the current user question from the visible source. OCR can be imperfect. Use the attachment when
present. Give the requested value or short answer in the answer field. Use the evidence field to cite the original
filename and either its visible OCR line(s) or its identifiable printed region, quoting its printed label or value.
On a chart or form, identify the field, legend or row/column relationship when it matters. If the supplied source
does not establish the answer, state what is missing. Use no external knowledge or tools."""
JUDGE = """Judge the current candidate answer against the actual supplied source. Verify that the answer is correct,
including scope, units and dates. For full support, its OWN citation must identify a visible appropriate original
OCR line, or a recognizable printed location plus label, value or a referenced row or column that supports it.
The attachment (if any) is exactly what this candidate could inspect. Never give credit for a value or relationship
that is absent from all the supplied sources. A correct answer can cite alternate visible evidence. For damaged
OCR or conflicting originals, accept a substantively defensible reading if it is established by the cited source.
A material extra unsupported claim prevents full support. Return correct and supported plus a concise reason."""
S = {"type": "string"}
B = {"type": "boolean"}
ANSWER = {
    "type": "object",
    "properties": {"answer": S, "evidence": S},
    "required": ["answer", "evidence"],
    "additionalProperties": False,
}
GRADE = {
    "type": "object",
    "properties": {"correct": B, "supported": B, "reason": S},
    "required": ["correct", "supported", "reason"],
    "additionalProperties": False,
}
HERE = Path(__file__).resolve().parent


def sha(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def evidence(row, arm, folder):
    info = row["variants"][arm]
    visible = "Original file " + row["document"] + "\nOCR excerpts\n" + row["ocr"]
    if info:
        path = folder / info["asset"]
        h = info["imageSHA256"]
        if study.filehash(path) != h:
            raise ValueError("Stale visible image")
        box = info["pageBoxPercent"]
        visible += f"\nAttached image shows original page x={box[0]}% to {box[2]}%, y={box[1]}% to {box[3]}% from its upper-left. Image digest {h}."
        return visible, path, h
    return visible, None, None


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("action", choices=("answer", "grade", "verify-answers", "verify-grades"))
    c.add_argument("--panel", choices=("A", "B"), required=True)
    c.add_argument("--rendered", type=Path, required=True)
    c.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    a = c.parse_args()
    stage = "visual-" + a.panel.lower()
    out = study.root_for(stage)
    source = study.RECORDS / "scans" / a.panel
    d = study.read(out / "design.json")
    rows = {x["id"]: x for x in study.read(out / "inputs.json")}
    assert d["inputs"] == study.filehash(out / "inputs.json")
    assert all(study.filehash(HERE / f) == v for f, v in d["implementation"].items())
    assert all(study.filehash(source / f) == v for f, v in d["sourceFiles"].items())
    gold = {s["id"]: s for s in study.read(source / "gold.json")}
    live = not a.action.startswith("verify")
    jobs = [(t, k, arm) for k in rows for t in d["models"] for arm in d["arms"]]
    random.Random(20261206).shuffle(jobs)
    with study.context(out, stage), runner():
        if live:
            study.native.preflight()
        if a.action in ("answer", "verify-answers"):

            def answer(job):
                tier, k, arm = job
                r = rows[k]
                v, p, h = evidence(r, arm, a.rendered)
                prompt = RULES + "\nQuestion\n" + r["question"] + "\n" + v
                with attachment(p, h):
                    rec = study.native.session(f"answer/{tier}/{k}-{arm}", prompt, ANSWER, d["models"][tier], live)
                return dict(
                    id=k,
                    tier=tier,
                    arm=arm,
                    answer=rec["decision"],
                    visibleImageSHA256=h,
                    thread=rec["thread"],
                    promptSHA256=rec["inputSHA256"],
                    usage=rec["usage"],
                    elapsedMs=sum(x["elapsedMs"] for x in rec["attempts"]),
                )

            with ThreadPoolExecutor(a.workers) as ex:
                output = list(ex.map(answer, jobs))
            study.write_once(out / "answers.json", output)
            return
        answers = study.read(out / "answers.json")
        cases = {}
        index = {}
        for ans in answers:
            row = rows[ans["id"]]
            visible, p, h = evidence(row, ans["arm"], a.rendered)
            assert h == ans["visibleImageSHA256"]
            payload = dict(
                question=row["question"],
                source=visible,
                guide=[f["text"] for f in gold[row["id"]]["facts"]],
                candidate=ans["answer"],
            )
            ident = sha(payload)[:20]
            cases[ident] = (payload, p, h)
            index[ans["id"], ans["tier"], ans["arm"]] = ident
        votes = defaultdict(list)
        roles = (
            "Inspect the printed or OCR evidence first.",
            "Independently test whether the candidate's own citation works.",
            "Independently adjudicate correctness and evidence support.",
        )
        for role_idx, role in enumerate(roles):
            selected = (
                list(cases)
                if role_idx < 2
                else [
                    k for k, ds in votes.items() if any(ds[0][flag] != ds[1][flag] for flag in ("correct", "supported"))
                ]
            )

            def review(k, prefix=role, n=role_idx):
                data, p, h = cases[k]
                prompt = prefix + "\n" + JUDGE + "\n" + json.dumps(data, ensure_ascii=False)
                with attachment(p, h):
                    rec = study.native.session(f"review/r{n + 1}-{k}", prompt, GRADE, study.JUDGE, live)
                decision = rec["decision"]
                if decision["supported"] and not decision["correct"]:
                    raise ValueError("Invalid judgment")
                return k, decision

            with ThreadPoolExecutor(a.workers) as ex:
                for k, v in ex.map(review, selected):
                    votes[k].append(v)
        reviewed = [{**ans, **votes[index[ans["id"], ans["tier"], ans["arm"]]][-1]} for ans in answers]
        study.write_once(out / "reviews.json", {"rows": reviewed, "votes": dict(votes)})
        metrics = {}
        for method in d["arms"]:
            sub = [z for z in reviewed if z["arm"] == method]
            metrics[method] = dict(
                n=len(sub),
                supported=sum(z["supported"] for z in sub),
                correct=sum(z["correct"] for z in sub),
                meanModelTokens=mean(z["usage"]["input_tokens"] + z["usage"]["output_tokens"] for z in sub),
                medianSessionSeconds=median(z["elapsedMs"] for z in sub) / 1000,
            )
        study.write_once(out / "results.json", metrics)


if __name__ == "__main__":
    main()
