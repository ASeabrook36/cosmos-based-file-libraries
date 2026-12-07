"""Ask a native-table library through the actual Codex MCP client with a replayable event log."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ask_section_library import citation_check, delivered_packet

from fli_demo.native_source import sha
from fli_demo.section_mcp import serve
from fli_demo.table_lookup_mcp import FamilyLibrary, FamilyServer
from fli_demo.verified_answer import add_options, print_openings, save_presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
from quota_cli import check_login, clean_env  # noqa: E402

CONFIGS = ("row_first", "family", "family_typed")
TEMPLATE = (
    "Answer the question using only the section_library MCP tools and the original source records they return. "
    "Use up to four retrieval calls. Cite the supplied filename:Lx-Ly references in square brackets for each "
    "substantive answer. If the records do not establish a unique answer, explain what can be determined. "
    "Do not use other tools.\n\nQuestion: "
)


class BudgetServer(FamilyServer):
    def __init__(self, corpus, config):
        super().__init__(
            FamilyLibrary(corpus, "family" if config == "family_typed" else config), config == "family_typed"
        )
        self.successful = 0

    def call(self, name, args):
        if self.successful >= 4:
            raise ValueError("Retrieval limit reached for this session.")
        packet = super().call(name, args)
        self.successful += 1
        return packet


def run(corpus, config, model, question, folder, *, library_id=None, originals=None, verified=True):
    check_login()
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "events.jsonl").exists():
        raise ValueError("This output folder already holds a native attempt")
    python = sys.executable
    server_args = [str(Path(__file__).resolve()), "--serve", "--corpus", str(corpus.resolve()), "--config", config]
    flags = ["codex", "--no-daemon", "-a", "never"]
    for feature in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
        flags.extend(["--disable", feature])
    flags += [
        "exec",
        "--ephemeral",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "-s",
        "read-only",
        "-m",
        model,
        "-c",
        'model_provider="openai"',
        "-c",
        'forced_login_method="chatgpt"',
        "-c",
        'web_search="disabled"',
        "-c",
        'model_reasoning_effort="medium"',
        "-c",
        f"mcp_servers.section_library.command={json.dumps(python)}",
        "-c",
        f"mcp_servers.section_library.args={json.dumps(server_args)}",
        "--json",
    ]
    prompt = TEMPLATE + question
    (folder / "prompt.txt").write_text(prompt)
    trace = {
        "question": question,
        "config": config,
        "model": model,
        "promptSHA256": sha(prompt.encode()),
        "calls": [],
        "answer": "",
        "usage": {},
        "session": None,
        "observedItemTypes": [],
        "errors": [],
    }
    t = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="fli-native-table-") as neutral:
        try:
            result = subprocess.run(
                flags + ["-C", neutral, "-"],
                input=prompt,
                text=True,
                capture_output=True,
                cwd=neutral,
                env=clean_env(),
                timeout=300,
            )
            output, error, code = result.stdout, result.stderr, result.returncode
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or b""
            error = exc.stderr or b""
            output = output.decode() if isinstance(output, bytes) else output
            error = error.decode() if isinstance(error, bytes) else error
            code = 124
    trace["elapsedSeconds"] = round(time.monotonic() - t, 3)
    (folder / "events.jsonl").write_text(output)
    (folder / "stderr.txt").write_text(error)
    trace["eventsSHA256"] = sha(output.encode())
    trace["exitCode"] = code
    for ln in output.splitlines():
        if not ln.startswith("{"):
            continue
        e = json.loads(ln)
        if e["type"] == "thread.started":
            trace["session"] = e["thread_id"]
        elif e["type"] == "turn.completed":
            trace["usage"] = e["usage"]
        elif e["type"] in {"turn.failed", "error"}:
            trace["errors"].append(e)
        elif e["type"] == "item.completed":
            it = e["item"]
            typ = it["type"]
            trace["observedItemTypes"].append(typ)
            if typ == "mcp_tool_call":
                assert it["server"] == "section_library"
                trace["calls"].append({k: it.get(k) for k in ("tool", "arguments", "status", "result", "error")})
            elif typ == "agent_message":
                trace["answer"] = it["text"]
            elif typ == "error":
                trace["errors"].append(it)
            elif typ not in {"reasoning", "plan"}:
                raise ValueError("Unexpected item in restricted MCP session: " + typ)
    trace["citationIssue"] = citation_check(trace["answer"], trace["calls"])
    passed_transport = code == 0 and bool(trace["usage"]) and bool(trace["session"])
    trace["attemptStatus"] = "completed" if passed_transport else "provider_or_client_failure"
    trace["evidenceCalls"] = sum(delivered_packet(c) is not None for c in trace["calls"])
    save_presentation(
        corpus, trace, folder / "trace.json", library_id=library_id, originals=originals, verified=verified
    )
    return trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", choices=CONFIGS, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--model", choices=("gpt-6.2-sol", "gpt-6-luna"), default="gpt-6.2-sol")
    parser.add_argument("--folder", type=Path)
    parser.add_argument("question", nargs="?")
    add_options(parser)
    a = parser.parse_args()
    if a.serve:
        serve(BudgetServer(a.corpus, a.config))
    elif not a.question or a.folder is None:
        parser.error("--folder and a question are required for a native session")
    else:
        t = run(
            a.corpus,
            a.config,
            a.model,
            a.question,
            a.folder,
            library_id=a.library_id,
            originals=a.originals,
            verified=not a.literal_citations,
        )
        print(t["answer"])
        print_openings(t, a.folder / "trace.json", stream=sys.stderr)
        if t["attemptStatus"] != "completed" or not t["evidenceCalls"] or t["citationIssue"]:
            parser.exit(1, (t["citationIssue"] or "No evidence-backed completed answer") + "\n")


if __name__ == "__main__":
    main()
