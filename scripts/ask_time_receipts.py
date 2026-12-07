"""Ask the native Codex time-library client with ordinary citations or bounded per-result receipts."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ask_section_library import citation_check, delivered_packet

from fli_demo.tz_mcp import DEFAULT
from fli_demo.tz_receipts import resolve_answer
from fli_demo.tz_source import sha

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
from quota_cli import check_login, clean_env, load, save  # noqa: E402

TEMPLATE = (
    "Answer the question using only the section_library MCP tools and their original source records. "
    "Use up to four calls. Cite relevant source lines [filename:Lx-Ly] at the claim they support. "
    "If an individual conversion provides citeResult, you can cite that token exactly, in square brackets next "
    "to the matching result. It opens the original records used for that single conversion. "
    "If records do not establish a unique answer, explain what can be determined. Do not use other tools.\n\nQuestion: "
)


def read_attempt(folder, question):
    prompt = TEMPLATE + question
    metadata = load(folder / "attempt.json")
    raw = (folder / "events.jsonl").read_bytes()
    assert metadata["eventsSHA256"] == sha(raw) and metadata["promptSHA256"] == sha(prompt.encode())
    events = [json.loads(s) for s in raw.splitlines() if s.startswith(b"{")]
    items = [e["item"] for e in events if e["type"] == "item.completed"]
    assert all(i["type"] in {"mcp_tool_call", "agent_message", "reasoning", "plan", "error"} for i in items)
    calls = [i for i in items if i["type"] == "mcp_tool_call"]
    assert all(c["server"] == "section_library" and c["tool"] in {"search_passages", "convert_time"} for c in calls)
    packets = [p for c in calls if (p := delivered_packet(c)) is not None]
    raw_answer = next((i["text"] for i in reversed(items) if i["type"] == "agent_message"), "")
    rendered, used, issue = resolve_answer(raw_answer, packets)
    sessions = [e["thread_id"] for e in events if e["type"] == "thread.started"]
    usage = [e["usage"] for e in events if e["type"] == "turn.completed"]
    assert len(sessions) <= 1 and len(usage) <= 1
    return {
        **metadata,
        "question": question,
        "rawAnswer": raw_answer,
        "answer": rendered,
        "usedReceipts": used,
        "citationIssue": issue or citation_check(rendered, calls),
        "calls": calls,
        "usage": usage[0] if usage else {},
        "sessionSHA256": sha(sessions[0].encode()) if sessions else None,
        "evidenceCalls": len(packets),
        "completed": bool(metadata["exitCode"] == 0 and sessions and usage),
    }


def run(study, enabled, zic, model, question, folder):
    check_login()
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "events.jsonl").exists():
        raise ValueError("First attempt already exists")
    server_args = ["-m", "fli_demo.tz_receipts", "--study", str(study.resolve()), "--zic", str(zic)]
    if not enabled:
        server_args += ["--ordinary-citations"]
    options = {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "web_search": "disabled",
        "model_reasoning_effort": "medium",
        "mcp_servers.section_library.command": sys.executable,
        "mcp_servers.section_library.args": server_args,
    }
    cmd = ["codex", "--no-daemon", "-a", "never"]
    for f in ("plugins", "apps", "shell_tool", "unified_exec", "multi_agent"):
        cmd += ["--disable", f]
    cmd += ["exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "-s", "read-only", "-m", model]
    for k, v in options.items():
        cmd += ["-c", k + "=" + json.dumps(v)]
    prompt = TEMPLATE + question
    with tempfile.TemporaryDirectory(prefix="fli-time-cite-") as neutral:
        t = time.monotonic()
        try:
            p = subprocess.run(
                cmd + ["--json", "-C", neutral, "-"],
                input=prompt.encode(),
                capture_output=True,
                env=clean_env(),
                cwd=neutral,
                timeout=300,
            )
            code, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as e:
            code, out, err = 124, e.stdout or b"", e.stderr or b""
        elapsed = round(time.monotonic() - t, 3)
    (folder / "events.jsonl").write_bytes(out)
    (folder / "stderr.txt").write_bytes(err)
    save(
        folder / "attempt.json",
        {
            "exitCode": code,
            "elapsedSeconds": elapsed,
            "eventsSHA256": sha(out),
            "promptSHA256": sha(prompt.encode()),
            "model": model,
            "resultReceiptsEnabled": enabled,
        },
    )
    return read_attempt(folder, question)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("question")
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--study", type=Path, default=DEFAULT)
    p.add_argument("--zic", default="zic")
    p.add_argument("--model", choices=("gpt-6-luna", "gpt-6.2-sol"), default="gpt-6-luna")
    p.add_argument("--ordinary-citations", action="store_true")
    a = p.parse_args()
    print(run(a.study, not a.ordinary_citations, a.zic, a.model, a.question, a.folder)["answer"])
