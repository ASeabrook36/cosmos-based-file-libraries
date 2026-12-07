"""Run matched question-blind source-tool choices on two local open-weight readers."""

import argparse
import gzip
import json
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import sha, wire
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.workspace_build.reader import Library

from . import actions, offline
from .operations import Catalog
from .reader import CACHE, OUT

HERE = Path(__file__).parent
RESULT = study.RECORDS / "workspace-chooser"


def read_stage(stage):
    sample_root = offline.OUT / stage
    sample = study.read(sample_root / "sample.json")
    if stage == "strict":
        from .freeze import verify

        verify()
    base = OUT / "development" if stage == "pilot" else OUT
    qroot = study.RECORDS / "workspace-build" if stage == "pilot" else OUT
    snapshots = {}
    for panel in sample["panels"]:
        names = ("packets.jsonl.gz",)
        snapshots[panel] = [study.filehash(base / panel / n) for n in names] + [
            study.filehash(qroot / panel / "queries.json")
        ]
    seal = dict(
        sample=study.filehash(sample_root / "sample.json"),
        files={
            n: study.filehash(HERE / n)
            for n in ("actions.py", "interactive.py", "actions_protocol.md", "operations.py", "reader.py", "offline.py")
        },
        source=snapshots,
    )
    study.write_once(RESULT / stage / "design.json", seal)
    return sample, base, qroot


def request(model, root, system, prompt, schema, limit):
    key = sha(wire([model.size, system, prompt, schema, limit, offline.SEED]))
    path = root / "calls" / (key + ".json")
    if not path.exists():
        received = model.run(system, prompt, schema, limit)
        study.write_once(path, dict(key=key, receipt=received))
    record = study.read(path)
    assert key == record["key"]
    return key, record["receipt"]


def run_case(model, root, lib, cat, q, base, special):
    start = time.perf_counter()
    ctx = actions.decision_context(lib, cat, q, base, special)
    prep = time.perf_counter() - start
    key, call = request(
        model,
        root,
        actions.instructions(special),
        "Question\n" + q + "\n\n" + ctx["view"],
        actions.schema(special),
        260,
    )
    plan = call["answer"] or {}
    observations = [(key, call)]
    total_text = ctx["view"]
    sources = ctx["sources"].copy()
    result = {k: plan.get(k) for k in ("status", "answer", "citations")}
    valid = False
    if plan.get("action") != "finish":
        start = time.perf_counter()
        extra, more, valid = actions.execute_action(lib, cat, ctx, plan, q)
        prep += time.perf_counter() - start
        text = extra if valid else "The requested operation could not be verified from this source."
        total_text += "\n\n" + text
        sources.extend(more)
        key, follow = request(
            model, root, offline.INSTRUCTIONS, "Question\n" + q + "\n\nEvidence\n" + total_text, offline.SCHEMA, 220
        )
        observations.append((key, follow))
        result = follow["answer"] or {}
    else:
        valid = plan.get("hit") == 0
    charge = Counter()
    for _, r in observations:
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            charge[k] += r["usage"].get(k, 0)
    return dict(
        decision=plan,
        actionValid=valid,
        answer=result,
        sources=sources,
        visibleText=total_text,
        visibleSHA256=sha(total_text),
        sourceTokens=tokens(total_text),
        plannerViewTokens=tokens(ctx["view"]),
        offered=ctx["offers"],
        calls=[k for k, _ in observations],
        usage=dict(charge),
        serviceSeconds=prep,
        seconds=prep + sum(r["totalSeconds"] for _, r in observations),
    )


def run(stage, size):
    sample, base, qroot = read_stage(stage)
    root = RESULT / stage
    jobs = []
    for panel, items in sample["panels"].items():
        for row in items[:15]:
            qid = row["id"]
            arms = ("read", "source") if int(sha(wire([panel, qid, size]))[:2], 16) % 2 else ("source", "read")
            jobs.extend((panel, qid, a) for a in arms)
    expected = {wire(j): root / size / (sha(wire(j)) + ".json.gz") for j in jobs}
    with ExitStack() as stack:
        model = None
        for panel in sample["panels"]:
            scoped = [(p, q, a) for p, q, a in jobs if p == panel and not expected[wire((p, q, a))].exists()]
            if not scoped:
                continue
            if model is None:
                model = stack.enter_context(offline.LocalModel(size, "auto"))
            neutral = {q["id"]: q["question"] for q in study.read(qroot / panel / "queries.json")}
            with gzip.open(base / panel / "packets.jsonl.gz", "rt") as f:
                needed = {q for p, q, a in scoped}
                packets = {r["id"]: r["arms"]["1900/flat190"] for raw in f if (r := json.loads(raw))["id"] in needed}
            with ExitStack() as local:
                lib = Library(CACHE / "local-index-v1" / panel, local)
                cat = Catalog(lib.docs)
                for p, q, a in scoped:
                    target = expected[wire((p, q, a))]
                    observation = run_case(model, root, lib, cat, neutral[q], packets[q], a == "source")
                    observation.update(id=q, panel=p, arm=a, size=size)
                    assert observation["sourceTokens"] <= 1900
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tmp = target.with_suffix(".partial")
                    tmp.write_bytes(gzip.compress(wire(observation).encode(), mtime=0))
                    tmp.replace(target)
                    print(
                        stage,
                        p,
                        size,
                        q,
                        a,
                        observation["decision"].get("action"),
                        round(observation["seconds"], 2),
                        flush=True,
                    )
    study.write_once(
        root / (size + "-complete.json"),
        dict(design=study.filehash(root / "design.json"), cases={k: study.filehash(p) for k, p in expected.items()}),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["pilot", "strict"])
    cli.add_argument("size", choices=["small", "large"])
    x = cli.parse_args()
    run(x.stage, x.size)
