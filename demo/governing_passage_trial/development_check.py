"""Reproduce the second reader's candidate-discovery check on the already-opened first corpus."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from demo.governing_passage_trial.reader_v2 import GoverningLibrary
from fli_demo import governing_passages as original

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture"
OUT = ROOT / "records/governing-passage-trial-20261206/transfer-v2/development-activation.json"


def source_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wire(packet, q, mode):
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "search_passages", "arguments": {"query": q}}},
    ]
    command = [
        sys.executable,
        "-m",
        "demo.governing_passage_trial.reader_v2",
        "--corpus",
        str(FIXTURE / "corpus"),
        "--arm",
        mode,
    ]
    proc = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
    )
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [e["id"] for e in events] == [1, 2, 3]
    assert events[1]["result"]["tools"][0]["name"] == "search_passages"
    r = events[2]["result"]
    assert not r["isError"] and r["structuredContent"]["text"] == packet[mode]["text"]
    assert json.loads(r["content"][0]["text"]) == r["structuredContent"]
    return hashlib.sha256(r["structuredContent"]["text"].encode()).hexdigest()


def run():
    rows = []
    corpus = FIXTURE / "corpus"
    first, second = original.GoverningLibrary(corpus), GoverningLibrary(corpus)
    try:
        for q in json.loads((FIXTURE / "gold.json").read_bytes()):
            seeds = first.hits(q["question"])
            v1 = first.pair(q["question"])
            v2 = second.pair(q["question"])
            assert v1["base"] == v2["base"]
            row = {
                "id": q["id"],
                "genre": q["genre"],
                "v1CandidateCount": sum(1 for h in seeds for _ in first.candidates(h)),
                "v2DefinitionsInSeedFiles": {h.name: len(second.definitions[h.name]) for h in seeds},
                "v2Relations": v2["relations"],
                "v2CardsDiffer": v2["nearby"]["text"] != v2["governing"]["text"],
                "v2Tokens": v2["nearby"]["tokens"],
            }
            assert row["v2Tokens"] == v2["governing"]["tokens"]
            if not rows:
                row["v2ActualWireSHA256"] = {mode: wire(v2, q["question"], mode) for mode in ("nearby", "governing")}
            rows.append(row)
    finally:
        first.close()
        second.close()
    return {
        "scope": "Development check of both readers on the original six source documents.",
        "v1ImplementationSHA256": source_hash(Path(original.__file__)),
        "v2ImplementationSHA256": source_hash(HERE / "reader_v2/__init__.py"),
        "questionsSHA256": source_hash(FIXTURE / "gold.json"),
        "distinctCardsByGenre": dict(Counter(r["genre"] for r in rows if r["v2CardsDiffer"])),
        "relationsByType": dict(Counter(x["type"] for r in rows for x in r["v2Relations"])),
        "rows": rows,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    data = run()
    if args.verify:
        assert json.loads(OUT.read_bytes()) == data
    else:
        OUT.parent.mkdir(exist_ok=True, parents=True)
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(data["distinctCardsByGenre"], data["relationsByType"])
