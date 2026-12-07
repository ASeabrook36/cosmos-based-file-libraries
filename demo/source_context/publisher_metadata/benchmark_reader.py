"""Measure added source and packaging tokens and local latency for the publisher edition-field reader."""

import argparse
import json
import random
import statistics
import time
from collections import Counter
from pathlib import Path

import tiktoken

from fli_demo.publisher_metadata_mcp import library
from fli_demo.section_mcp import encoded

ROOT = Path(__file__).resolve().parents[3]
HISTORY = ROOT / "demo/section_discovery"
ARMS = ("plain", "context", "governing_context", "publisher_context")
TOK = tiktoken.get_encoding("cl100k_base")


def tokens(text):
    return len(TOK.encode(text, disallowed_special=()))


def pctl(data):
    ordered = sorted(data)
    return {
        "n": len(ordered),
        "p50Ms": round(statistics.median(ordered), 3),
        "p95Ms": round(ordered[(len(ordered) * 95 + 99) // 100 - 1], 3),
        "maxMs": round(max(ordered), 3),
    }


def measure(path):
    qs = json.loads((path / "evaluation/questions.json").read_bytes())
    libs = {}
    builds = {}
    for arm in ARMS:
        start = time.perf_counter_ns()
        libs[arm] = library(path / "corpus", arm)
        builds[arm] = round((time.perf_counter_ns() - start) / 1e6, 3)
    stats = {arm: Counter() for arm in ARMS}
    samples = {arm: [] for arm in ARMS}
    changed = 0
    try:
        for q in qs:
            packets = {}
            for arm in ARMS:
                packet, reasons = libs[arm].packet(q["question"])
                packets[arm] = packet["sources"]
                assert packets[arm][: len(packets["plain"])] == packets["plain"]
                extra = packets[arm][len(packets["plain"]) :]
                stats[arm].update(
                    {
                        "queries": 1,
                        "extraRanges": len(extra),
                        "extraSourceTokens": sum(tokens(s["text"]) for s in extra),
                        "serializedResultTokens": tokens(encoded(packet)),
                        "serializedBytes": len(encoded(packet).encode()),
                    }
                )
                if arm == "publisher_context":
                    stats[arm]["publisherDeclarationLinesSelected"] += sum(
                        r["relation"] == "publisher_declared_edition" for x in reasons for r in x["selection"]
                    )
            changed += packets["publisher_context"] != packets["governing_context"]
        schedule = [(arm, q["question"]) for q in qs for arm in ARMS] * 8
        random.Random(43931).shuffle(schedule)
        for arm, question in schedule:
            start = time.perf_counter_ns()
            libs[arm].search(question)
            samples[arm].append((time.perf_counter_ns() - start) / 1e6)
        return {
            "questions": len(qs),
            "changedFromPreviousReader": changed,
            "documentsWithExplicitEditionField": len(libs["publisher_context"].context.by_doc),
            "indexBuildMs": builds,
            "packetTotals": {k: dict(v) for k, v in stats.items()},
            "localQueryMs": {k: pctl(v) for k, v in samples.items()},
        }
    finally:
        for lib in libs.values():
            lib.db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wca-study", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    prior = [HISTORY, HISTORY / "hard", *(HISTORY / "hard" / n for n in ("reserve", "transfer", "long"))]
    result = {
        "method": "Local in-process search excludes MCP transport and model execution. Build all readers once, "
        "then interleave eight within-question iterations per reader. Packet accounting uses cl100k_base for "
        "both extra text and complete serialized responses; UTF-8 bytes are recorded separately. One "
        "query per frozen question. WCA was already observed when this reader was designed. Older studies "
        "check behavioral drift under the new mechanism.",
        "wca": measure(a.wca_study),
        "historical": {str(path.relative_to(HISTORY)): measure(path) for path in prior},
        "modelCalls": 0,
        "azureRequests": 0,
    }
    a.output.write_text(json.dumps(result, indent=2) + "\n")
