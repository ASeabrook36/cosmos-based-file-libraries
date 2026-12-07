"""Freeze and run the adaptive table lookup arm with the paired compact opening."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from demo.table_citation_lab import trial as base  # noqa: E402
from fli_demo.table_evidence_lookup_mcp import LOOKUP_HELP, PROPS, TableEvidenceServer  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = base.OUT / "recovery"
WORK = base.WORK / "recovery"
model = base.model
CHOICE = model.qc.field_schema(
    {"type": {"type": "string", "enum": ["answer", "search", "lookup"]}, "text": {"type": "string"}}
)
ADVERTISEMENT = (
    ' You may also return type "lookup" with text containing the JSON arguments for lookup_table_rows. '
    + LOOKUP_HELP
    + ' Example arguments: {"filters":[{"field":"Item","values":["003","007"]}]}.'
)


def freeze():
    # Hash the new method, inherited implementation, and the already-sealed primary release.
    # The recovery design and its instructions do not read corpus, question keys, or answer records.
    files = [
        Path(__file__),
        HERE / "protocol.md",
        ROOT / "src/fli_demo/table_evidence_lookup_mcp.py",
        ROOT / "tests/test_table_evidence_lookup_mcp.py",
        Path(base.__file__),
        Path(model.__file__),
        Path(model.prior.__file__),
        Path(model.qc.__file__),
        base.OUT / "manifest.json",
    ]
    info = {
        "files": {str(p.relative_to(ROOT)): base.sha(p.read_bytes()) for p in files},
        "modelIDs": base.MODELS,
        "instructions": base.INSTRUCTIONS,
        "addedInstructions": ADVERTISEMENT,
        "tool": PROPS,
        "choice": CHOICE,
        "final": base.FINAL,
        "maxFollowups": base.MAX_FOLLOW,
        "quotaGuard": model.prior.USAGE_CEILING,
        "runtimeOptions": model.OPTIONS,
        "disabledFeatures": model.DISABLED,
    }
    path = OUT / "freeze.json"
    if path.exists():
        assert base.read(path) == json.loads(json.dumps(info)), "Frozen sources or method changed"
    else:
        base.save(path, info)
    return base.sha(path.read_bytes())


def lookup_packet(server, action):
    start = time.perf_counter_ns()
    try:
        if len(action) > 8192:
            raise ValueError("Lookup arguments exceed 8192 characters")
        args = json.loads(action)
        reply = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "lookup_table_rows", "arguments": args},
            }
        )["result"]
        if reply["isError"]:
            raise ValueError(reply["content"][0]["text"])
        raw = reply["structuredContent"]
        # The model consumes the published MCP text representation, including all counts and aliases.
        view = reply["content"][0]["text"]
        labels = raw.get("rowCitations", {})
        meta = {"match": raw["match"]}
        sources = [base.old.compact(s) for s in raw["sources"]]
    except (ValueError, RecursionError) as exc:
        meta, sources, labels = {"error": str(exc)}, [], {}
        view = "Request error: " + str(exc)
    return dict(
        query=action,
        action="lookup",
        sources=sources,
        labels=labels,
        metadata=meta,
        view=view,
        viewTokens=base.old.token_count(view),
        searchMs=(time.perf_counter_ns() - start) / 1e6,
    )


def prompt(question, evidence, remaining):
    # Preserve the primary prompt verbatim when all actions are ordinary searches, adding only the advertised choice.
    turns = "\n\n".join(
        ("Lookup: " if p.get("action") == "lookup" else "Search: ") + p["query"] + "\n" + p["view"] for p in evidence
    )
    options = (
        'Return type "answer" with your answer in text, or type "search" with the new query in text.' + ADVERTISEMENT
        if remaining
        else 'Return type "answer" with your final answer in text.'
    )
    return (
        f"{base.INSTRUCTIONS}\n\nQuestion\n{question}\n\n{turns}\n\nFurther searches available: {remaining}. {options}"
    )


def verify_turn(receipt, get):
    for a in receipt["attempts"]:
        data = get(f"events-{a['n']}.jsonl")
        assert base.sha(data) == a["eventsSHA256"]
        events = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
        incident = model.classify(events)
        if incident:
            assert receipt.get("failure") == "rejected_runtime_action" and receipt.get("incident") == incident
        completed = [e for e in events if e["type"] == "turn.completed"]
        assert len(completed) == a["completedTurns"] <= 1
        if completed:
            assert receipt["usage"] == completed[0]["usage"]
            if receipt["decision"] is not None:
                assert receipt["thread"] == next(e["thread_id"] for e in events if e["type"] == "thread.started")
                replies = [
                    e["item"]["text"]
                    for e in events
                    if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                ]
                assert receipt["decision"] == json.loads(replies[-1])


def run(tier, replay):
    release = freeze()
    assert base.seal() == base.sha((base.OUT / "manifest.json").read_bytes())
    model.MODEL = base.MODELS[tier]
    jobs = [{**j, "arm": "lookup"} for j in base.schedule(tier) if j["arm"] == "compact"]
    assert len(jobs) == 20
    dest, work = OUT / tier, WORK / tier
    plan = dict(model=model.MODEL, order=jobs, manifest=release, quotaGuard=model.prior.USAGE_CEILING)
    if (dest / "plan.json").exists():
        assert plan == base.read(dest / "plan.json")
    else:
        assert not replay
        base.save(dest / "plan.json", plan)
    stream, archive = dest / "traces.json.gz", dest / "model-events.zip"
    previous = None
    if replay:
        previous = json.loads(gzip.decompress(stream.read_bytes()))
        assert len(previous) == len(jobs)
    else:
        model.qc.check_login()
        (work / "neutral").mkdir(parents=True, exist_ok=True)
    results = []
    with ZipFile(archive if replay else work / "events.zip", "r" if replay else "w", ZIP_DEFLATED) as z:
        for order, job in enumerate(jobs, 1):
            family = job["family"]
            server = TableEvidenceServer(base.HERE / "fixture" / family / "originals", library_id="transfer-" + family)
            server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
                }
            )
            server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
            evidence, steps = [], []
            failure, answer = None, ""
            action, argument = "search", job["question"]
            try:
                for number in range(base.MAX_FOLLOW + 1):
                    packet = (
                        lookup_packet(server, argument)
                        if action == "lookup"
                        else base.public_packet(server, "compact", argument)
                    )
                    if number == 0:
                        with base.server_for(family, "compact") as control:
                            assert base.timing_free(packet) == base.timing_free(
                                base.public_packet(control, "compact", argument)
                            )
                    if replay:
                        old = previous[order - 1]["searches"][number]
                        assert base.timing_free(packet) == base.timing_free(old)
                        packet["searchMs"] = old["searchMs"]
                    evidence.append(packet)
                    remaining = base.MAX_FOLLOW - number
                    text = prompt(job["question"], evidence, remaining)
                    if number == 0:
                        assert text == base.prompt(job["question"], evidence, remaining) + ADVERTISEMENT
                    schema = CHOICE if remaining else base.FINAL
                    prefix = f"{order:03}-{number}"
                    folder = work / "sessions" / prefix
                    if replay:
                        receipt = previous[order - 1]["turns"][number]
                        verify_turn(receipt, lambda filename, prefix=prefix: z.read(prefix + "/" + filename))
                    else:
                        if (folder / "receipt.json").is_file():
                            receipt = base.read(folder / "receipt.json")
                        else:
                            receipt, _ = model.call_model(work, folder, text, schema)
                        verify_turn(receipt, lambda filename, folder=folder: (folder / filename).read_bytes())
                        for a in receipt["attempts"]:
                            name = f"events-{a['n']}.jsonl"
                            z.write(folder / name, prefix + "/" + name)
                    assert receipt["inputSHA256"] == base.sha(text.encode()) and receipt["model"] == model.MODEL
                    assert receipt["schemaSHA256"] == model.prior.digest_obj(schema)
                    steps.append(receipt)
                    if failure := receipt.get("failure"):
                        break
                    decision = receipt["decision"]
                    action, argument = decision["type"], decision["text"]
                    if action == "answer":
                        answer = argument
                        break
                    argument = argument.strip()
                    if action == "search" and not 0 < len(argument) <= 1024:
                        failure = "invalid_search_query"
                        break
                binding = base.bind(server, "compact", answer, evidence)
            finally:
                server.library.db.close()
                if server.grid:
                    server.grid.db.close()
            usage = Counter()
            for s in steps:
                usage.update(s["usage"])
            result = dict(
                **job,
                order=order,
                model=model.MODEL,
                answer=answer,
                failure=failure,
                binding=binding,
                turns=steps,
                searches=evidence,
                usage=dict(usage),
                elapsedMs=sum(p["searchMs"] for p in evidence)
                + sum(a["elapsedMs"] for s in steps for a in s["attempts"]),
            )
            if replay:
                assert result == previous[order - 1]
            else:
                base.save(work / "cases" / f"{order:03}.json", result)
            results.append(result)
            print(f"{tier} {order}/{len(jobs)} {job['id']} turns {len(steps)}", flush=True)
        threads = [s["thread"] for r in results for s in r["turns"] if s["thread"]]
        assert len(threads) == len(set(threads))
    if not replay:
        import shutil

        shutil.copyfile(work / "events.zip", archive)
        stream.write_bytes(
            gzip.compress(json.dumps(results, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
        )
        readings = [base.read(p) for p in sorted((work / "meter").glob("*.json"))]
        assert len(readings) >= sum(len(s["attempts"]) for r in results for s in r["turns"])
        base.save(dest / "quota-readings.json", readings)
    print(tier, len(results), "cases", len(threads), "sessions", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", choices=base.MODELS)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if args.tier:
        run(args.tier, args.verify)
    else:
        print(freeze())
