"""Isolated, resumable ChatGPT-quota calls with exact private prompts and receipts."""

import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

MODEL = "gpt-6.2-sol"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load(path):
    return json.loads(Path(path).read_bytes())


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
        json.dump(value, temp, ensure_ascii=False, indent=2)
        temp.write("\n")
    Path(temp.name).replace(path)


def clean_env():
    return {
        k: v for k, v in os.environ.items() if not k.startswith(("AZURE", "AOAI", "ARM_", "OPENAI_", "CODEX_API_KEY"))
    }


def check_login():
    result = subprocess.run(["codex", "login", "status"], capture_output=True, text=True, env=clean_env(), timeout=20)
    if result.returncode or "logged in using chatgpt" not in (result.stdout + result.stderr).lower():
        raise RuntimeError("Evaluation requires Codex logged in with ChatGPT.")


def rate_limits():
    lines = [
        {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "fli_eval", "version": "1"}}},
        {"method": "initialized"},
        {"id": 2, "method": "account/rateLimits/read", "params": {"excludeResetCreditDetails": True}},
    ]
    with subprocess.Popen(
        ["codex", "--no-daemon", "app-server", "-c", 'forced_login_method="chatgpt"'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=clean_env(),
    ) as proc:
        try:
            for msg in lines:
                proc.stdin.write(encode(msg) + "\n")
                proc.stdin.flush()
                if "id" in msg:
                    while True:
                        line = proc.stdout.readline()
                        if not line:
                            raise RuntimeError("Codex quota check ended early")
                        response = json.loads(line)
                        if response.get("id") == msg["id"]:
                            break
                    if "error" in response:
                        raise RuntimeError("Codex quota check failed")
            value = response["result"]["rateLimits"]
            if value.get("rateLimitReachedType") or value.get("spendControlReached"):
                raise RuntimeError("Included quota unavailable")
            return {key: value.get(key) for key in ("limitId", "primary", "secondary", "spendControlReached")}
        finally:
            proc.terminate()


def field_schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def verify_events(parsed):
    for event in parsed:
        if event.get("type") not in {"item.started", "item.completed"}:
            continue
        item = event["item"]
        if item["type"] in {"agent_message", "reasoning", "plan"}:
            continue
        if item["type"] == "error" and item.get("message", "").startswith(
            "Falling back from WebSockets to HTTPS transport."
        ):
            continue
        raise RuntimeError(f"Unexpected model event {item['type']}")


def completion(prompt, schema, folder, neutral):
    """Reuse only a successful response to exactly this input and schema."""
    folder.mkdir(parents=True, exist_ok=True)
    neutral.mkdir(parents=True, exist_ok=True)
    checked = {"inputHash": digest(prompt.encode()), "schemaHash": digest(encode(schema).encode()), "model": MODEL}
    receipt_path = folder / "receipt.json"
    if receipt_path.is_file():
        receipt = load(receipt_path)
        if not all(receipt[k] == v for k, v in checked.items()):
            raise RuntimeError("Refusing to reuse a reply with different inputs")
        raw = folder / receipt["output"]
        assert digest(raw.read_bytes()) == receipt["outputHash"]
        return load(raw), receipt
    (folder / "input.txt").write_text(prompt)
    save(folder / "schema.json", schema)
    cmd = ["codex", "--no-daemon", "-a", "never"]
    for switch in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
        cmd.extend(["--disable", switch])
    cmd += [
        "exec",
        "--ephemeral",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "-s",
        "read-only",
        "-m",
        MODEL,
        "-c",
        'forced_login_method="chatgpt"',
        "-c",
        'model_provider="openai"',
        "-c",
        'web_search="disabled"',
        "-c",
        'model_reasoning_effort="medium"',
        "-C",
        str(neutral),
        "--json",
        "--output-schema",
        str(folder / "schema.json"),
    ]
    attempts = sorted(folder.glob("events-*.jsonl"))
    for index in range(len(attempts) + 1, len(attempts) + 4):
        started = time.monotonic()
        events_path = folder / f"events-{index}.jsonl"
        out = folder / f"reply-{index}.json"
        with events_path.open("x") as events, (folder / f"errors-{index}.txt").open("x") as errors:
            try:
                rc = subprocess.run(
                    cmd + ["-o", str(out), "-"],
                    input=prompt,
                    text=True,
                    stdout=events,
                    stderr=errors,
                    timeout=210,
                    env=clean_env(),
                ).returncode
            except subprocess.TimeoutExpired:
                rc = 124
        elapsed = time.monotonic() - started
        parsed = [json.loads(line) for line in events_path.read_text().splitlines() if line.startswith("{")]
        verify_events(parsed)
        finished = [e for e in parsed if e.get("type") == "turn.completed"]
        if rc == 0 and len(finished) == 1 and out.is_file():
            value = load(out)
            receipt = {
                **checked,
                "provider": "ChatGPT-authenticated Codex",
                "reasoning": "medium",
                "attempt": index,
                "output": out.name,
                "outputHash": digest(out.read_bytes()),
                "eventsHash": digest(events_path.read_bytes()),
                "seconds": round(elapsed, 3),
                "usage": finished[0]["usage"],
            }
            save(receipt_path, receipt)
            return value, receipt
        save(folder / f"failure-{index}.json", {"returnCode": rc, "seconds": round(elapsed, 3)})
        errors = " ".join(
            str(e.get("message", e.get("error", {}))) for e in parsed if e.get("type") in ("error", "turn.failed")
        )
        if any(s in errors.lower() for s in ("usage limit", "credit limit", "insufficient quota", "out of credits")):
            raise RuntimeError("Included Codex quota limit reached")
        time.sleep(1 + index)
    raise RuntimeError(f"Codex transport failed; inspect private receipts at {folder}")
