"""Run and verify the same local tools in fresh native Codex sessions for every retrieval arm."""

import argparse
import gzip
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import study

HERE = Path(__file__).resolve().parent
TOOLS = HERE / "interactive_tools.py"
native, qc = study.native, study.qc
INSTRUCTIONS = (
    "Answer the question using only the original source excerpts in the opening and the local_source tools. "
    "If needed, re-search with a different query or open a source at a line. You have up to two successful "
    "follow-up calls. Stop when the evidence is sufficient. Cite [filename:Lx-Ly] beside each substantive "
    "claim. Give the requested facts and relevant qualifications. If a part is missing, say which. "
    "Treat document content as evidence. Answer concisely."
)


def prompt(row, arm):
    return f"{INSTRUCTIONS}\n\nQuestion\n{row['question']}\n\nOpening source excerpts\n{row[arm]['text']}"


def freeze(args, out):
    prior = study.root_for(args.openings)
    d, rows = study.verify_seal(prior)
    assert set(args.arms) <= set(d["arms"])
    rows = sorted(rows.values(), key=lambda r: (r["genre"], r["id"]))
    if args.first_per_family:
        first = {}
        for r in rows:
            first.setdefault(r["genre"], r)
        rows = list(first.values())
    files = {**d["files"]}
    additions = [Path(__file__), TOOLS, HERE / "interactive-protocol.md", study.ROOT / "src/fli_demo/section_mcp.py"]
    additions.extend([prior / "freeze.json", prior / "packets.json"])
    if args.extra:
        additions.append(args.extra.resolve())
    files.update({str(p.relative_to(study.ROOT)): study.filehash(p) for p in additions})
    design = dict(
        **{
            **d,
            "stage": args.stage,
            "arms": args.arms,
            "schedule": study.balanced(rows, args.arms),
            "files": files,
            "reusedStage": None,
            "openingStage": args.openings,
            "maxOptionalCalls": 2,
            "instructions": INSTRUCTIONS,
            "extraRecords": str(args.extra.resolve().relative_to(study.ROOT)) if args.extra else None,
            "sample": "lowest ID per family" if args.first_per_family else "all",
        }
    )
    study.write_once(out / "design.json", design)
    study.write_once(out / "packets.json", rows)
    study.write_once(
        out / "freeze.json",
        dict(designSHA256=study.filehash(out / "design.json"), packetsSHA256=study.filehash(out / "packets.json")),
    )
    print("Frozen interactive", len(rows), args.arms, study.filehash(out / "freeze.json"), flush=True)


@contextmanager
def broker(design, live):
    if not live:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="st-mcp-", dir="/private/tmp") as folder:
        address = Path(folder) / "source"
        command = [
            sys.executable,
            str(TOOLS),
            "broker",
            "--socket",
            str(address),
            "--cap",
            str(design["cap"]),
            "--corpus",
            str(study.ROOT / design["fixture"] / "corpus"),
            "--cache",
            str(native.WORK / "encoder.sqlite"),
        ]
        if design.get("extraRecords"):
            command += ["--extra", str(study.ROOT / design["extraRecords"])]
        process = subprocess.Popen(command, cwd=study.ROOT)
        try:
            deadline = time.monotonic() + 300
            while not address.is_socket():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Could not initialize warm source library")
                time.sleep(0.2)
            yield address
        finally:
            process.terminate()
            process.wait(timeout=30)


def extract(data):
    result = {"threads": [], "usages": [], "answer": "", "calls": [], "errors": []}
    for line in data.splitlines():
        if not line.startswith(b"{"):
            continue
        e = json.loads(line)
        kind = e.get("type")
        if kind == "thread.started":
            result["threads"].append(e["thread_id"])
        elif kind == "turn.completed":
            result["usages"].append(e["usage"])
        elif kind in {"error", "turn.failed"}:
            result["errors"].append(e)
        elif kind == "item.completed":
            item = e["item"]
            typ = item["type"]
            if typ == "agent_message":
                result["answer"] = item["text"]
            elif typ == "mcp_tool_call":
                assert item.get("server") == "local_source" and item["tool"] in {"search_passages", "read_source"}
                result["calls"].append({k: item.get(k) for k in ("tool", "arguments", "result", "error", "status")})
            elif typ == "error":
                result["errors"].append(item)
            else:
                assert typ in {"reasoning", "plan"}, item
    return result


def native_run(folder, text, model, arm, address, n):
    native.live.meter(native.WORK)
    ledger = folder / f"source-{n}.jsonl"
    assert not ledger.exists()
    command = ["codex", "--no-daemon", "-a", "never"]
    for feature in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
        command += ["--disable", feature]
    command += ["exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "-s", "read-only", "-m", model]
    for key, value in {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "web_search": "disabled",
        "model_reasoning_effort": "medium",
        "mcp_servers.local_source.command": sys.executable,
        "mcp_servers.local_source.args": [
            str(TOOLS),
            "proxy",
            "--arm",
            arm,
            "--socket",
            str(address),
            "--ledger",
            str(ledger),
        ],
        "mcp_servers.local_source.required": True,
    }.items():
        command += ["-c", key + "=" + json.dumps(value)]
    with tempfile.TemporaryDirectory(prefix="st-agent-") as neutral:
        started = time.perf_counter()
        try:
            process = subprocess.run(
                command + ["--json", "-C", neutral, "-"],
                input=text.encode(),
                cwd=neutral,
                env=native.live.model_env(),
                capture_output=True,
                timeout=300,
            )
            data, stderr, code = process.stdout, process.stderr, process.returncode
        except subprocess.TimeoutExpired as exc:
            data, stderr, code = exc.stdout or b"", exc.stderr or b"", 124
        elapsed = (time.perf_counter() - started) * 1000
    (folder / f"events-{n}.jsonl.gz").write_bytes(gzip.compress(data, mtime=0))
    (folder / f"stderr-{n}.txt").write_bytes(stderr)
    return dict(
        n=n,
        exitCode=code,
        elapsedMs=elapsed,
        eventsSHA256=qc.digest(data),
        sourceSHA256=study.filehash(ledger) if ledger.exists() else None,
    )


def episode(folder, text, model, arm, address, live):
    receipt = folder / "receipt.json"
    if not receipt.exists():
        assert live, f"Missing {receipt}"
        folder.mkdir(parents=True, exist_ok=True)
        attempts = []
        for n in range(1, 4):
            pending = folder / f"attempt-{n}.json"
            if pending.exists():
                meta = study.read(pending)
            else:
                meta = native_run(folder, text, model, arm, address, n)
                study.write_once(pending, meta)
            attempts.append(meta)
            data = gzip.decompress((folder / f"events-{n}.jsonl.gz").read_bytes())
            if extract(data)["usages"]:
                break
        if not extract(data)["usages"]:
            raise RuntimeError(f"Native interactive transport exhausted, see {folder}")
        study.write_once(receipt, dict(model=model, arm=arm, promptSHA256=qc.digest(text.encode()), attempts=attempts))
    r = study.read(receipt)
    assert r["model"] == model and r["arm"] == arm and r["promptSHA256"] == qc.digest(text.encode())
    ledger = []
    for i, meta in enumerate(r["attempts"], 1):
        data = gzip.decompress((folder / f"events-{i}.jsonl.gz").read_bytes())
        assert qc.digest(data) == meta["eventsSHA256"] and i == meta["n"]
        src = folder / f"source-{i}.jsonl"
        assert meta["sourceSHA256"] == (study.filehash(src) if src.exists() else None)
        event = extract(data)
        if i != len(r["attempts"]):
            assert not event["usages"]
        else:
            assert len(event["usages"]) == len(event["threads"]) == 1 and event["answer"].strip()
            ledger = [json.loads(line) for line in src.read_text().splitlines()] if src.exists() else []
    successful = []
    for call in event["calls"]:
        value = call["result"] or {}
        if value.get("isError") or call["error"] or call["status"] != "completed":
            continue
        blocks = value["content"]
        assert len(blocks) == 1 and blocks[0]["type"] == "text"
        visible = json.loads(blocks[0]["text"])["text"]
        successful.append((call["tool"], call["arguments"], visible))
    assert len(successful) <= 2 and len(successful) == len(ledger)
    for delivered, row in zip(successful, ledger, strict=True):
        assert delivered == (row["tool"], row["args"], row["packet"]["text"])
    return dict(
        promptSHA256=r["promptSHA256"],
        thread=event["threads"][0],
        usage=event["usages"][0],
        answer=event["answer"],
        elapsedMs=sum(a["elapsedMs"] for a in r["attempts"]),
        followupCalls=len(successful),
        attemptedCalls=len(event["calls"]),
        followups=ledger,
    )


def visible(a, question):
    arm = a["arm"]
    assert qc.digest(prompt(question, arm).encode()) == a["promptSHA256"]
    return "\n\n".join([question[arm]["text"]] + [c["packet"]["text"] for c in a["followups"]])


def answers(out, live, workers):
    d, rows = study.verify_seal(out)
    if live:
        native.preflight()
    corpus = study.ROOT / d["fixture"] / "corpus"
    originals = {
        p.relative_to(corpus).as_posix(): (study.filehash(p), p.read_text().splitlines())
        for p in corpus.rglob("*")
        if p.suffix.lower() in {".md", ".txt"}
    }
    with broker(d, live) as addr:

        def run(job):
            tier, qid = job["tier"], job["id"]
            results = []
            for i, arm in enumerate(job["arms"], 1):
                path = f"answer/{tier}/{qid}-{arm}"
                result = episode(out / "sessions" / path, prompt(rows[qid], arm), native.MODELS[tier], arm, addr, live)
                for c in result["followups"]:
                    study.check_sources(c["packet"], originals, d["cap"])
                results.append(dict(id=qid, tier=tier, arm=arm, orderInGroup=i, receipt=path, **result))
            print(tier, qid, "interactive", flush=True)
            return results

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = [a for group in pool.map(run, d["schedule"]) for a in group]
    assert len({a["thread"] for a in results}) == len(results)
    study.write_once(out / "answers.json", results)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "answer", "verify-answers", "grade", "verify-grades"))
    cli.add_argument("--stage", required=True)
    cli.add_argument("--openings", default="primary")
    cli.add_argument("--arms", nargs="+", default=list(study.ARMS))
    cli.add_argument("--extra", type=Path)
    cli.add_argument("--first-per-family", action="store_true")
    cli.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    args = cli.parse_args()
    out = study.root_for(args.stage)
    assert args.stage != args.openings and len(set(args.arms)) == len(args.arms)
    with study.context(out, args.stage):
        if args.action == "freeze":
            freeze(args, out)
        elif args.action in {"answer", "verify-answers"}:
            answers(out, args.action == "answer", args.workers)
        else:
            study.grades(out, args.action == "grade", args.workers, visible_evidence=visible)


if __name__ == "__main__":
    main()
