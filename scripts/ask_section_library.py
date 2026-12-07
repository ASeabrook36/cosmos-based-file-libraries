"""Ask a local library a question through Codex's native MCP client."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from fli_demo.local_retrieval_mcp import MODES
from fli_demo.section_discovery import ARMS
from fli_demo.section_evidence_mcp import POLICIES
from fli_demo.section_links_mcp import ARMS as LINK_POLICIES
from fli_demo.section_row_links_mcp import ARM as ANCHORED_POLICY
from fli_demo.source_view import expand
from fli_demo.verified_answer import add_options, print_openings, save_presentation

HERE = Path(__file__).resolve().parents[1]
LIBRARY = HERE / "demo/section_discovery"


def delivered_packet(call):
    if call["status"] != "completed" or not call["result"]:
        return None
    result = call["result"]
    if result.get("is_error") or result.get("isError"):
        return None
    packet = result.get("structured_content") or result.get("structuredContent")
    if packet is None:
        packet = json.loads(result["content"][0]["text"])
    return expand(packet) if packet.get("kind") == "source_passages" and "documents" in packet else packet


def citation_check(answer, calls):
    """Accept adjoining excerpts only when every line of one source revision was delivered."""
    spans = defaultdict(list)
    revisions = {}
    for call in calls:
        packet = delivered_packet(call)
        if packet is None:
            continue
        for row in packet.get("sources", []):
            name, revision = row["document"], row.get("source_sha256")
            if revisions.setdefault(name, revision) != revision:
                return f"Multiple source revisions delivered for {name}."
            spans[name].append((row["start_line"], row["end_line"]))
    names = [re.escape(n) for n in sorted(spans, key=len, reverse=True)]
    names.append(r"[\w.-]+\.md")
    pattern = r"(?<![\w.-])(" + "|".join(names) + r"):L(\d+)(?:[-–]L?(\d+))?"
    for document, start, end in re.findall(pattern, answer):
        lo, hi = int(start), int(end or start)
        needed = lo
        for first, last in sorted(spans[document]):
            if first <= needed <= last:
                needed = last + 1
        if hi < lo or needed <= hi:
            return f"Unverified source citation: {document}:L{lo}-L{hi}."
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", help="Question about the selected document library")
    parser.add_argument(
        "--arm",
        choices=("passage_only", *MODES, *ARMS, *POLICIES, *LINK_POLICIES, ANCHORED_POLICY),
        default="headings",
    )
    parser.add_argument("--model", choices=("gpt-6.2-sol", "gpt-6-luna"), default="gpt-6.2-sol")
    parser.add_argument("--presentation", choices=("raw", "compact"), default="raw")
    parser.add_argument("--max-searches", type=int, help="Maximum successful searches in this native MCP session")
    parser.add_argument("--corpus", type=Path, default=LIBRARY / "corpus")
    parser.add_argument("--descriptions", type=Path, default=LIBRARY / "descriptions-reviewed.json")
    parser.add_argument("--trace", type=Path, help="Save source tool calls and the answer as JSON")
    parser.add_argument("--event-log", type=Path, help="Save the Codex JSON event stream for offline verification")
    add_options(parser)
    options = parser.parse_args()
    if (options.presentation == "compact" or options.max_searches is not None) and options.arm not in MODES:
        parser.error("This setting requires a source-context retrieval mode")
    if options.max_searches is not None and options.max_searches < 1:
        parser.error("--max-searches must be positive")
    auth = subprocess.run(["codex", "login", "status"], text=True, capture_output=True)
    if auth.returncode or "Logged in using ChatGPT" not in (auth.stdout + auth.stderr):
        parser.exit(2, "Sign in to Codex with ChatGPT to use this quota-backed client.\n")
    module = "fli_demo.section_mcp"
    if options.arm in POLICIES:
        module = "fli_demo.section_evidence_mcp"
    elif options.arm in LINK_POLICIES:
        module = "fli_demo.section_links_mcp"
    elif options.arm == ANCHORED_POLICY:
        module = "fli_demo.section_row_links_mcp"
    elif options.arm in MODES:
        module = "fli_demo.local_retrieval_mcp"
    server_args = ["-m", module, "--corpus", str(options.corpus.resolve()), "--arm", options.arm]
    if options.arm == "passage_only":
        server_args = [str(LIBRARY / "evaluation/run_passage_only.py"), "--serve", str(options.corpus.resolve())]
    if options.arm == "descriptions" or options.arm in POLICIES:
        server_args += ["--descriptions", str(options.descriptions.resolve())]
    if options.arm in MODES:
        server_args += ["--presentation", options.presentation]
        if options.max_searches is not None:
            server_args += ["--max-searches", str(options.max_searches)]
    flags = ["codex", "--no-daemon", "-a", "never"]
    for feature in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
        flags += ["--disable", feature]
    flags += [
        "exec",
        "--ephemeral",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "-s",
        "read-only",
        "-m",
        options.model,
        "-c",
        'model_provider="openai"',
        "-c",
        'forced_login_method="chatgpt"',
        "-c",
        'web_search="disabled"',
        "-c",
        'model_reasoning_effort="medium"',
        "-c",
        f"mcp_servers.section_library.command={json.dumps(sys.executable)}",
        "-c",
        f"mcp_servers.section_library.args={json.dumps(server_args)}",
        "--json",
    ]
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("AZURE", "ARM_", "AOAI", "OPENAI_", "CODEX_API_KEY"))
    }
    retrieval = (
        "Search for original passages and refine the query as needed"
        if options.arm in {"passage_only", *MODES}
        else "Search the library and open relevant original evidence"
    )
    prompt = (
        "Answer using the section_library MCP tools. " + retrieval + ", "
        "and cite supplied filename:Lx-Ly references for every factual claim. Section descriptions are "
        "navigation hints only. If the sources cannot support an answer, explain precisely what is missing. "
        "Do not use any other tools. "
        + (f"Use at most {options.max_searches} searches. " if options.max_searches else "")
        + "\n\nQuestion: "
        + options.question
    )
    calls, answer, usage = [], [], None
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="fli-mcp-question-") as neutral:
        result = subprocess.run(
            flags + ["-C", neutral, "-"],
            input=prompt,
            text=True,
            capture_output=True,
            cwd=neutral,
            env=env,
            timeout=300,
        )
    wall_seconds = time.monotonic() - started
    if options.event_log:
        options.event_log.write_text(result.stdout, encoding="utf-8")
    session, observed_types = None, []
    for line in result.stdout.splitlines():
        if not line.startswith("{"):
            continue
        event = json.loads(line)
        if event.get("type") == "thread.started":
            session = event["thread_id"]
        elif event.get("type") == "item.completed":
            item = event["item"]
            observed_types.append(item["type"])
            if item["type"] == "mcp_tool_call":
                if item.get("server") != "section_library":
                    parser.exit(1, "Unexpected MCP server.\n")
                calls.append({k: item.get(k) for k in ("tool", "arguments", "status", "result", "error")})
                print(f"  {item['tool']}", file=sys.stderr)
            elif item["type"] == "agent_message":
                answer.append(item["text"])
        elif event.get("type") == "turn.completed":
            usage = event["usage"]
    if result.returncode or not any(delivered_packet(c) is not None for c in calls) or not answer or not usage:
        print(result.stderr[-1500:], file=sys.stderr)
        parser.exit(1, "Could not obtain an answer with a successful local MCP call.\n")
    final = answer[-1]
    issue = citation_check(final, calls)
    trace = {
        "question": options.question,
        "arm": options.arm,
        "model": options.model,
        "presentation": options.presentation,
        "maxSearches": options.max_searches,
        "wallSeconds": round(wall_seconds, 3),
        "session": session,
        "observedItemTypes": observed_types,
        "promptSHA256": hashlib.sha256(prompt.encode()).hexdigest(),
        "eventsSHA256": hashlib.sha256(result.stdout.encode()).hexdigest(),
        "citationIssue": issue,
        "calls": calls,
        "answer": final,
        "usage": usage,
    }
    save_presentation(
        options.corpus,
        trace,
        options.trace,
        library_id=options.library_id,
        originals=options.originals,
        verified=not options.literal_citations,
    )
    print_openings(trace, options.trace, stream=sys.stderr)
    if issue:
        parser.exit(1, issue + "\n")
    print(final)


if __name__ == "__main__":
    main()
