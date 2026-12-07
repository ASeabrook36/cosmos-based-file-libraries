"""Collect actual model decisions, execute supported reads, and blind-grade the resulting sourced answers."""

import argparse
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import review_completeness, study
from demo.library_transfer.published_pdf import terminal
from demo.library_transfer.published_pdf.outcomes import extra

from . import controller, reach
from .reader import CAP, HERE, OUT, STATIC, load, questions, sha, sources, tokens, wire

STAGE = study.root_for("mixed-operations-native")
INTERACTIVE = ("readingTools", "sourceTools")
ARMS = (*STATIC, *INTERACTIVE)


def freeze():
    if (STAGE / "freeze.json").exists():
        study.verify_seal(STAGE)
        return
    assert study.read(OUT / "hybrid-reach.json")["nativeGate"]
    qs = []
    gold = []
    refs = {}
    files = [
        Path(__file__),
        HERE / "reader.py",
        HERE / "controller.py",
        HERE / "calculate.py",
        HERE / "editions.py",
        HERE / "results.py",
        HERE.parent / "version_mcp/service.py",
        HERE.parent / "verified_table_ops/operation.py",
        HERE.parent / "sql_scalar_semantics/adapter.py",
        HERE / "protocol.md",
        HERE / "controller-protocol.md",
        OUT / "hybrid-reach.json",
    ]
    for panel in "AB":
        folder = OUT / panel
        g = reach.labels(panel)
        files.extend(
            (
                folder / "hybrid/complete.json",
                folder / "prose/eval.json",
                folder / "version/eval.json",
                folder / "table/gold.json",
                folder / "version/connector.json",
            )
        )
        corrections = {}
        if (folder / "version/grader-notes.json").is_file():
            notes = folder / "version/grader-notes.json"
            corrections = study.read(notes)
            files.append(notes)
        sealed = study.read(folder / "hybrid/complete.json")["receipts"]
        for q in questions(panel):
            qid = q["id"]
            path = folder / "hybrid" / (qid + ".json.gz")
            assert study.filehash(path) == sealed[qid]
            public = {**q, "genre": panel, "kind": g[qid]["family"]}
            raw = g[qid]
            rule = (
                "Answer each requested part, with the right source and material qualifier. Accept equivalent "
                "values or alternative claims established by the respondent's actual cited evidence. If a question "
                "presumes a particular table or file, a value from a different source is unsupported. Correctly "
                "pointing out missing scope is a grounded response but does not deliver the benchmark's requested "
                "answer. Do not count a valid site-wide edition count as a complete list for a different series. "
                "A complete calculation certifies only the exact row set and the operation its displayed receipt "
                "records. Examples alone cannot support an exhaustive aggregate. Judge the displayed headers, "
                "facts and calculations, including complete original tables reproduced in plain text. "
                "Publisher's answer or accepted alternatives: " + str(raw["answer"])
            )
            if qid in corrections:
                rule += "\nIndependent original-source review: " + str(corrections[qid])
            if raw.get("evidenceNote"):
                rule += "\nPublisher scope review: " + str(raw["evidenceNote"])
            gold.append(dict(**public, answer=str(raw["answer"]), facts=[dict(text=rule, evidence=[])]))
            qs.append(
                {**public, "panel": panel, "sourceArchive": str(path.relative_to(study.ROOT)), "sha": sealed[qid]}
            )
            refs[qid] = dict(
                panel=panel,
                family=raw["family"],
                targetIds=raw["targetIds"],
                subjectIds=raw.get("targetSeriesIds") or raw["targetIds"],
            )
    study.write_once(STAGE / "metadata.json", refs)
    study.write_once(STAGE / "fixture/gold.json", gold)
    study.design(
        SimpleNamespace(
            stage=STAGE.name,
            arms=list(ARMS),
            cap=CAP,
            reuse_baselines=None,
            seal_file=[*files, STAGE / "metadata.json"],
        ),
        STAGE,
        STAGE / "fixture",
    )
    study.write_once(STAGE / "packets.json", qs)
    study.write_once(
        STAGE / "freeze.json",
        dict(designSHA256=study.filehash(STAGE / "design.json"), packetsSHA256=study.filehash(STAGE / "packets.json")),
    )


def call(label, prompt, schema, model, live):
    try:
        r = terminal.read_or_run(STAGE, label, prompt, schema, model, live)
        row = dict(
            receipt=label,
            thread=r["thread"],
            usage=r["usage"],
            decision=r["decision"],
            failed=False,
            seconds=sum(a["elapsedMs"] for a in r["attempts"]) / 1000,
        )
    except terminal.ToolAttempt:
        row = dict(receipt=label, thread=None, usage={}, decision={}, failed=True, seconds=None)
    charged, retries = extra(STAGE, label)
    charged.update(row["usage"])
    row.update(charged=dict(charged), excluded=retries, promptSHA=sha(prompt))
    return row


def groups(workers, live):
    spec, inputs = study.verify_seal(STAGE)
    if live:
        study.native.preflight()
    panels = {p: {d["id"]: d for d in sources(p)} for p in "AB"}

    def task(job):
        q, t = job["id"], job["tier"]
        cfg = inputs[q]
        path = study.ROOT / cfg["sourceArchive"]
        assert study.filehash(path) == cfg["sha"]
        r = load(path)
        panel = cfg["panel"]
        model = study.native.MODELS[t]
        records = []
        for a in job["arms"]:
            observed = []
            decision = None
            trace = None
            local_ms = 0
            menu_text = ""
            if a in INTERACTIVE:
                special = a == "sourceTools"
                menu_text = wire(controller.menu(r, panels[panel], special))
                p = controller.prompt(cfg["question"], r, panels[panel], special)
                plan = call(f"route/{t}/{q}-{a}", p, controller.schema(special), model, live)
                observed.append(plan)
                decision = plan["decision"]
                if plan["failed"]:
                    evidence = r["initial"]
                    trace = dict(finish=False, valid=False, action="invalid", reason="ineligible external tool")
                else:
                    start = time.perf_counter()
                    evidence, trace = controller.execute(panel, r, panels[panel], special, decision)
                    local_ms = 1000 * (time.perf_counter() - start)
            else:
                evidence = r["static"][a]
            if trace and trace["finish"]:
                final = observed[-1]
                answer = decision["answer"]
            else:
                p = study.native.prompt(cfg["question"], evidence["text"])
                final = call(f"answer/{t}/{q}-{sha(p)[:18]}", p, study.native.live.FINAL, model, live)
                observed.append(final)
                answer = final["decision"].get("answer", "No source-only answer was produced.")
            use = Counter()
            for item in observed:
                use.update(item["charged"])
            seconds = [item["seconds"] for item in observed]
            records.append(
                dict(
                    id=q,
                    tier=t,
                    arm=a,
                    answer=answer,
                    failed=final["failed"],
                    visible=evidence["text"],
                    visibleSHA256=evidence["sha"],
                    visibleHitMetadata=menu_text if trace and trace["finish"] else "",
                    menuTokens=tokens(menu_text),
                    sourceTokens=evidence["tokens"],
                    cumulativeSourceTokens=(
                        r["initial"]["tokens"] + evidence["tokens"] if len(observed) > 1 else evidence["tokens"]
                    ),
                    promptSHA256=final["promptSHA"],
                    receipt=final["receipt"],
                    thread=final["thread"],
                    trace=trace,
                    calls=[{k: v for k, v in o.items() if k != "decision"} for o in observed],
                    usage=dict(use),
                    elapsedMs=1000 * sum(seconds) if all(v is not None for v in seconds) else None,
                    operationMS=local_ms,
                )
            )
        return records

    with ThreadPoolExecutor(workers) as pool:
        captured = [r for group in pool.map(task, spec["schedule"]) for r in group]
    dest = STAGE / "answers.json"
    if dest.exists():
        # Original timing is measured during execution, all support/cost receipts are re-opened both times.
        first = {(x["id"], x["tier"], x["arm"]): x["operationMS"] for x in study.read(dest)}
        for r in captured:
            r["operationMS"] = first[r["id"], r["tier"], r["arm"]]
    study.write_once(dest, captured)


def visible(a, unused):
    assert sha(a["visible"]) == a["visibleSHA256"]
    if a["visibleHitMetadata"]:
        return a["visible"] + "\n\nSource metadata for the numbered [H#] hits\n" + a["visibleHitMetadata"]
    return a["visible"]


def run(workers, freeze_only):
    with patch.object(study.native, "INSTRUCTION", controller.FINAL_RULES):
        freeze()
        if freeze_only:
            return
        with study.context(STAGE, STAGE.name), review_completeness.validate_batches(STAGE):
            assert study.native.live.USAGE_CEILING == 90
            if not (STAGE / "answers.json").exists():
                groups(workers, True)
            groups(workers, False)
            if not (STAGE / "reviews.json").exists():
                study.grades(STAGE, True, workers, visible)
            study.grades(STAGE, False, workers, visible)
        from . import results

        results.run()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, choices=[1, 2], default=2)
    cli.add_argument("--freeze-only", action="store_true")
    args = cli.parse_args()
    run(args.workers, args.freeze_only)
