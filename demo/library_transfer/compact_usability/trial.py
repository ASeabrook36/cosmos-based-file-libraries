"""Run true included-quota read-only model sessions, retaining exact request, source and quota receipts."""

import argparse
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for
from demo.library_transfer.hierarchy_navigation.trial import interactive

from . import product as p


def events(data):
    result = dict(threads=[], usage=[], calls=[], answer="")
    for line in data.splitlines():
        if not line.startswith(b"{"):
            continue
        e = json.loads(line)
        kind = e.get("type")
        if kind == "thread.started":
            result["threads"].append(e["thread_id"])
        if kind == "turn.completed":
            result["usage"].append(e["usage"])
        if kind == "item.completed":
            it = e["item"]
            typ = it["type"]
            if typ == "agent_message":
                result["answer"] = it["text"]
            elif typ == "mcp_tool_call":
                assert it["server"] == "local_source" and it["tool"] in {
                    "open_result",
                    "open_source",
                    "open_evidence",
                    "follow_link",
                }
                result["calls"].append(it)
            else:
                assert typ in {"reasoning", "plan", "error"}, typ
    return result


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def episode(folder, prompt, model, arm, live):
    receipt = folder / "receipt.json"
    hashed = study.qc.digest(prompt.encode())
    if not receipt.exists():
        assert live
        folder.mkdir(parents=True, exist_ok=True)
        attempts = []
        for n in range(1, 4):
            meta = folder / f"attempt-{n}.json"
            if not meta.exists():
                job = interactive.native_run(folder, prompt, model, arm, p.OUT, n)
                state = folder / f"source-{n}.transport.jsonl"
                job["wireSHA256"] = study.filehash(state) if state.exists() else None
                study.write_once(meta, job)
            attempts.append(study.read(meta))
            data = gzip.decompress((folder / f"events-{n}.jsonl.gz").read_bytes())
            if events(data)["usage"]:
                break
        if not events(data)["usage"]:
            raise RuntimeError(f"Native response not completed: {folder}")
        study.write_once(receipt, dict(arm=arm, model=model, promptSHA256=hashed, attempts=attempts))
    record = study.read(receipt)
    assert (record["arm"], record["model"], record["promptSHA256"]) == (arm, model, hashed)
    for n, entry in enumerate(record["attempts"], 1):
        data = gzip.decompress((folder / f"events-{n}.jsonl.gz").read_bytes())
        assert study.qc.digest(data) == entry["eventsSHA256"]
        src = folder / f"source-{n}.jsonl"
        wire = folder / f"source-{n}.transport.jsonl"
        assert entry["sourceSHA256"] == (study.filehash(src) if src.exists() else None)
        assert entry["wireSHA256"] == (study.filehash(wire) if wire.exists() else None)
        parsed = events(data)
        if n < len(record["attempts"]):
            assert not parsed["usage"]
    assert len(parsed["threads"]) == len(parsed["usage"]) == 1 and parsed["answer"].strip()
    produced = jsonl(src)
    transcript = jsonl(wire)
    calls = parsed["calls"]
    successful = [
        c
        for c in calls
        if c["status"] == "completed" and not c.get("error") and not (c.get("result") or {}).get("isError")
    ]
    assert len(produced) == len(successful) <= 2
    for c, v in zip(successful, produced, strict=True):
        assert c["tool"] == v["tool"] and c["arguments"] == v["args"]
        assert c["result"]["content"][0]["text"] == v["visibleText"]
        assert any(
            study.qc.digest(p.compact(z["response"].get("result")).encode()) == v["resultSHA"]
            for z in transcript
            if z["method"] == "tools/call"
        )
        assert v["spent"] <= p.TOTAL and v["sourceTokens"] <= p.READ
    return dict(
        answer=parsed["answer"],
        thread=parsed["threads"][0],
        usage=parsed["usage"][0],
        promptSHA256=hashed,
        elapsedMs=sum(r["elapsedMs"] for r in record["attempts"]),
        followups=produced,
        followupCalls=len(produced),
        attemptedCalls=len(calls),
        transport=transcript,
    )


def visible(result, q):
    arm = result["arm"]
    assert study.qc.digest(p.prompt(q, arm).encode()) == result["promptSHA256"]
    base = q["nearby"]["text"] if arm == "nearby" else q["canonicalOpening"]
    # Reading-view filenames are the exact opening locators. For text copies only, reading-view and original line
    # numbers coincide. Original HTML reopens carry their separately verified native byte and line ranges below.
    if q["original"].endswith(".md"):
        base += (
            "\nCitation alias: the original "
            + q["original"]
            + " and its "
            + q["original"]
            + ".md reading view share line numbers."
        )
    for e in result["followups"]:
        if not e["canonical"].strip():
            continue
        contact = (
            [e["ref"]]
            if arm == "compact"
            else [str(e["args"].get(k, "")) for k in ("handle", "unit_id", "edge_id") if e["args"].get(k)]
        )
        base += (
            "\n\n"
            + e["canonical"]
            + ("\nVerified citation aliases for this delivered evidence: " + ", ".join(contact) if contact else "")
        )
    return base


def answers(live, workers):
    d, qs = study.verify_seal(p.OUT)
    if live:
        study.native.preflight()

    def go(job):
        q = qs[job["id"]]
        tier = job["tier"]
        ret = []
        for j, arm in enumerate(job["arms"]):
            path = f"answer/{tier}/{q['id']}-{arm}"
            model = study.native.MODELS[tier]
            prompt = p.prompt(q, arm)
            if arm == "nearby":
                result = study.native.session(path, prompt, study.native.live.FINAL, model, live)
                rec = dict(
                    answer=result["decision"]["answer"],
                    thread=result["thread"],
                    usage=result["usage"],
                    promptSHA256=study.qc.digest(prompt.encode()),
                    elapsedMs=sum(x["elapsedMs"] for x in result["attempts"]),
                    followups=[],
                    attemptedCalls=0,
                    followupCalls=0,
                    transport=[],
                )
            else:
                rec = episode(p.OUT / "sessions" / path, prompt, model, arm, live)
            ret.append(dict(id=q["id"], arm=arm, tier=tier, orderInGroup=j + 1, receipt=path, **rec))
        if live:
            print("Completed", tier, q["id"], flush=True)
        return ret

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [r for group in pool.map(go, d["schedule"]) for r in group]
    assert len({r["thread"] for r in rows}) == len(rows) == len(qs) * 2 * 3
    study.write_once(p.OUT / "answers.json", rows)


def run(action, workers):
    if action == "queue":
        wait_for(study.root_for("capability-menu-independent") / "results-7-arms.json")
    live = action != "verify"
    with study.context(p.OUT, p.OUT.name), patch.object(interactive, "TOOLS", p.HERE / "transport.py"):
        if live and not (p.OUT / "answers.json").exists():
            answers(True, workers)
        answers(False, workers)
        if live and not (p.OUT / "reviews.json").exists():
            study.grades(p.OUT, True, workers, visible_evidence=visible)
        study.grades(p.OUT, False, workers, visible_evidence=visible)
        from .outcomes import report

        report()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=("queue", "live", "verify"))
    cli.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    args = cli.parse_args()
    run(args.action, args.workers)
