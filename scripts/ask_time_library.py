"""Use the actual Codex MCP client to query the named-release time library."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ask_section_library import citation_check, delivered_packet
from ask_table_library import TEMPLATE
from quota_cli import check_login, clean_env

from fli_demo.native_source import sha


def run(study, enabled, zic, model, question, folder):
    check_login()
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "events.jsonl").exists():
        raise ValueError("A first native attempt already exists")
    prompt = TEMPLATE + question
    (folder / "prompt.txt").write_text(prompt)
    args = ["-m", "fli_demo.tz_mcp", "--study", str(study.resolve()), "--zic", str(zic), "--max-calls", "4"]
    if not enabled:
        args += ["--search-only"]
    settings = {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "web_search": "disabled",
        "model_reasoning_effort": "medium",
        "mcp_servers.section_library.command": sys.executable,
        "mcp_servers.section_library.args": args,
    }
    cmd = ["codex", "--no-daemon", "-a", "never"]
    for feature in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
        cmd += ["--disable", feature]
    cmd += ["exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "-s", "read-only", "-m", model]
    for key, value in settings.items():
        cmd += ["-c", key + "=" + json.dumps(value)]
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="fli-time-native-") as neutral:
        try:
            p = subprocess.run(
                [*cmd, "--json", "-C", neutral, "-"],
                input=prompt,
                text=True,
                capture_output=True,
                env=clean_env(),
                cwd=neutral,
                timeout=300,
            )
            out, err, code = p.stdout, p.stderr, p.returncode
        except subprocess.TimeoutExpired as exc:
            out, err, code = exc.stdout or b"", exc.stderr or b"", 124
            out = out.decode() if isinstance(out, bytes) else out
            err = err.decode() if isinstance(err, bytes) else err
    (folder / "events.jsonl").write_text(out)
    (folder / "stderr.txt").write_text(err)
    ev = [json.loads(ln) for ln in out.splitlines() if ln.startswith("{")]
    items = [e["item"] for e in ev if e["type"] == "item.completed"]
    require_tools = {"mcp_tool_call", "reasoning", "plan", "agent_message", "error"}
    if any(
        i["type"] not in require_tools or (i["type"] == "mcp_tool_call" and i["server"] != "section_library")
        for i in items
    ):
        raise ValueError("Unexpected tool in restricted native session")
    calls = [
        {key: i.get(key) for key in ("tool", "arguments", "status", "result", "error")}
        for i in items
        if i["type"] == "mcp_tool_call"
    ]
    final = next((i["text"] for i in reversed(items) if i["type"] == "agent_message"), "")
    session = next((e["thread_id"] for e in ev if e["type"] == "thread.started"), None)
    usage = next((e["usage"] for e in ev if e["type"] == "turn.completed"), {})
    trace = {
        "question": question,
        "config": "computation" if enabled else "search",
        "model": model,
        "promptSHA256": sha(prompt.encode()),
        "eventsSHA256": sha(out.encode()),
        "calls": calls,
        "answer": final,
        "usage": usage,
        "session": session,
        "observedItemTypes": [i["type"] for i in items],
        "errors": [e for e in ev if e["type"] in {"error", "turn.failed"}] + [i for i in items if i["type"] == "error"],
        "elapsedSeconds": round(time.monotonic() - start, 3),
        "exitCode": code,
        "citationIssue": citation_check(final, calls),
        "attemptStatus": "completed" if code == 0 and session and usage else "provider_or_client_failure",
        "evidenceCalls": sum(delivered_packet(c) is not None for c in calls),
    }
    (folder / "trace.json").write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n")
    return trace


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("question")
    p.add_argument("--study", type=Path, required=True)
    p.add_argument("--zic", default="zic")
    p.add_argument("--search-only", action="store_true")
    p.add_argument("--model", choices=("gpt-6.2-sol", "gpt-6-luna"), default="gpt-6.2-sol")
    p.add_argument("--folder", type=Path, required=True)
    a = p.parse_args()
    print(run(a.study, not a.search_only, a.zic, a.model, a.question, a.folder)["answer"])
