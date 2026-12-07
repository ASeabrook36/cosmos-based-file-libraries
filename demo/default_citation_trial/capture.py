"""Run, capture or replay an actual mixed-library question through the default local reader."""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import json
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT / "records/default-citation-trial-20261206"
WORK = Path("/private/tmp/fli-default-citation-mixed-20261206")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import ask_file_library as client  # noqa: E402

from demo.structure_visibility import run_trial as quota  # noqa: E402

MODELS = {"luna": "gpt-6-luna", "sol": "gpt-6.2-sol"}
FIXTURE = HERE / "fixture"
read = quota.qc.load
save = quota.qc.save


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def gold():
    files = list(FIXTURE.rglob("gold.json"))
    assert len(files) == 1
    rows = read(files[0])
    assert len(rows) == 20 and len({q["id"] for q in rows}) == 20
    assert {q["kind"] for q in rows} == {"mixed", "table", "prose"}
    return {q["id"]: q for q in rows}


def corpus():
    dirs = [d for d in FIXTURE.rglob("originals") if any(d.glob("*.md"))]
    assert len(dirs) == 1
    return dirs[0]


def reader_files():
    roots = [ROOT / "src", ROOT / "scripts", ROOT / "demo/section_discovery/evaluation"]
    stack = [ROOT / "scripts/ask_file_library.py", ROOT / "src/fli_demo/file_library_mcp.py"]
    seen = set()
    while stack:
        path = stack.pop()
        if path in seen:
            continue
        seen.add(path)
        for node in ast.walk(ast.parse(path.read_text())):
            dirs = roots
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module else [a.name for a in node.names]
                if node.level:
                    dirs = [path.parents[node.level - 1]]
            else:
                continue
            for name in names:
                for directory in dirs:
                    candidate = directory.joinpath(*name.split(".")).with_suffix(".py")
                    if candidate.is_file():
                        stack.append(candidate)
    return sorted(seen)


def freeze():
    files = reader_files()
    files += [p for p in FIXTURE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"]
    files += [HERE / n for n in ("protocol.md", "capture.py", "grade.py", "measure.py")]
    files += [
        ROOT / "demo/row_header_trial/grade.py",
        ROOT / "demo/frozen_transfer/grade.py",
        Path(quota.__file__),
        Path(quota.qc.__file__),
    ]
    manifest = {
        "files": {str(p.relative_to(ROOT)): sha(p) for p in sorted(files)},
        "modelPrompt": client.TEMPLATE,
        "models": MODELS,
        "quotaStopPct": quota.USAGE_CEILING,
        "mode": "library",
        "maxSuccessfulCalls": 4,
    }
    path = OUT / "experiment-freeze.json"
    if path.exists():
        assert read(path) == manifest, sorted(
            k for k, v in manifest["files"].items() if read(path)["files"].get(k) != v
        )
    else:
        assert len(gold()) == 20 and corpus().is_dir()
        save(path, manifest)
    return path


def jobs(tier):
    truth = gold()
    ids = sorted(truth)
    repeats = {next(q for q in ids if truth[q]["kind"] == k) for k in ("table", "mixed", "prose")}
    random.Random(430709).shuffle(ids)
    if tier == "sol":
        ids.reverse()
    order = []
    for qid in ids:
        modes = ["verified"]
        if qid in repeats:
            i = sorted(repeats).index(qid)
            modes = ["literal", "verified"] if (i + int(tier == "sol")) % 2 else ["verified", "literal"]
        order.extend((qid, mode) for mode in modes)
    return order


def location(tier, qid, mode):
    return (OUT if mode == "verified" else OUT / "live-control") / tier / qid


def unpack(text):
    return [json.loads(line) for line in text.splitlines() if line.startswith("{")]


def verify_events(folder, q, model, mode):
    tr = read(folder / "trace.json")
    ev = gzip.decompress((folder / "events.jsonl.gz").read_bytes())
    assert tr["eventsSHA256"] == hashlib.sha256(ev).hexdigest()
    assert tr["promptSHA256"] == sha(folder / "prompt.txt")
    assert (folder / "prompt.txt").read_text() == client.TEMPLATE + q
    assert tr["model"] == model and tr["question"] == q and tr["config"] == "library"
    assert tr["tableCitations"]["mode"] == mode
    events = unpack(ev.decode())
    thread_ids = [e["thread_id"] for e in events if e["type"] == "thread.started"]
    completed = [e["usage"] for e in events if e["type"] == "turn.completed"]
    assert thread_ids == [tr["session"]] and completed == [tr["usage"]]
    calls = []
    messages = []
    for e in events:
        if e.get("type") != "item.completed":
            continue
        it = e["item"]
        if it["type"] == "mcp_tool_call":
            assert it["server"] == "section_library"
            calls.append({k: it.get(k) for k in ("tool", "arguments", "status", "result", "error")})
        elif it["type"] == "agent_message":
            messages.append(it["text"])
        else:
            assert it["type"] in ("reasoning", "plan", "error"), it["type"]
    assert calls == tr["calls"] and (messages[-1] if messages else "") == tr["answer"]
    assert sum(client.delivered_packet(c) is not None for c in calls) <= 4
    return tr


def visible_packets(trace):
    # The stdio server exposes the same JSON in text and structured content. Require the actual wire text.
    for c in trace["calls"]:
        if c["status"] != "completed" or not c["result"] or c["result"].get("is_error") or c["result"].get("isError"):
            continue
        blocks = c["result"].get("content", [])
        if len(blocks) != 1 or blocks[0].get("type") != "text":
            continue
        try:
            packet = json.loads(blocks[0]["text"])
        except json.JSONDecodeError:
            continue
        shadow = c["result"].get("structured_content", c["result"].get("structuredContent"))
        if shadow is not None and packet != shadow:
            continue
        yield packet


def visible_sources(trace):
    rows = {}
    for packet in visible_packets(trace):
        for s in packet.get("sources", []):
            key = (s["document"], s["start_line"], s["end_line"])
            if key in rows:
                assert rows[key] == s
            rows[key] = s
    return list(rows.values())


def invoke(tier, qid, mode):
    model = MODELS[tier]
    q = gold()[qid]["question"]
    dest = location(tier, qid, mode)
    if (dest / "receipt.json").exists():
        return verify_events(dest, q, model, mode)
    dest.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 3):
        folder = WORK / "answers" / tier / mode / qid / f"attempt-{attempt}"
        meter = folder.parent / f"quota-{attempt}.json"
        wallpath = folder.parent / f"wall-{attempt}.json"
        if not (folder / "trace.json").exists():
            if folder.exists():
                raise RuntimeError(f"Interrupted or off-contract session needs inspection: {folder}")
            reading = quota.meter(WORK)
            save(meter, reading)
            args = [
                sys.executable,
                str(ROOT / "scripts/ask_file_library.py"),
                "--corpus",
                str(corpus()),
                "--model",
                model,
                "--folder",
                str(folder),
            ]
            if mode == "literal":
                args += ["--literal-citations"]
            start = time.perf_counter()
            result = subprocess.run([*args, q], cwd=ROOT, env=quota.model_env(), capture_output=True)
            ms = (time.perf_counter() - start) * 1000
            save(wallpath, {"processMs": ms, "cliExit": result.returncode})
            if not (folder / "trace.json").exists():
                (folder.parent / f"client-stderr-{attempt}.txt").write_bytes(result.stderr)
                raise RuntimeError(f"Client failed before producing trace: {folder}; {result.stderr.decode()[-800:]}")
        tr = read(folder / "trace.json")
        if tr["attemptStatus"] != "completed":
            events = unpack((folder / "events.jsonl").read_text())
            if any(e["type"] == "turn.completed" for e in events):
                raise RuntimeError(f"Completed turn with failed transport: {folder}")
            shutil.copytree(folder, dest / f"transport-{attempt}", dirs_exist_ok=True)
            continue
        for p in folder.iterdir():
            if p.name == "events.jsonl":
                (dest / "events.jsonl.gz").write_bytes(gzip.compress(p.read_bytes(), mtime=0))
            elif p.name != "stderr.txt":
                shutil.copy2(p, dest / p.name)
        valid = verify_events(dest, q, model, mode)
        save(
            dest / "receipt.json",
            {
                "tier": tier,
                "id": qid,
                "mode": mode,
                **read(wallpath),
                "attempt": attempt,
                "quota": read(meter),
                "files": {p.name: sha(p) for p in sorted(dest.iterdir()) if p.is_file()},
            },
        )
        return valid
    raise RuntimeError(f"Both transports failed for {dest}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", choices=MODELS)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not args.tier:
        print(freeze())
        return
    freeze()
    ids = set()
    for qid, mode in jobs(args.tier):
        if args.verify:
            folder = location(args.tier, qid, mode)
            receipt = read(folder / "receipt.json")
            assert all(sha(folder / f) == h for f, h in receipt["files"].items())
            tr = verify_events(folder, gold()[qid]["question"], MODELS[args.tier], mode)
        else:
            tr = invoke(args.tier, qid, mode)
        assert tr["session"] not in ids
        ids.add(tr["session"])
        print(args.tier, qid, mode, tr["evidenceCalls"], round(tr["elapsedSeconds"], 2), flush=True)


if __name__ == "__main__":
    main()
