"""Measure source text, model-facing MCP text, and complete tool-result serialization separately."""

import argparse
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.eval.service_parity import client
from demo.library_transfer.reader.engine import tokens
from fli_demo.section_mcp import encoded


def measure(cache, output):
    stage = study.root_for("native-financial-rows")
    design, rows = study.verify_seal(stage)
    corpus = study.ROOT / design["fixture"] / "corpus"
    records = []
    with client(corpus, "source_context", cache) as call:
        for row in rows.values():
            doc = row["table_first900"]["sources"][0]["document"]
            for tool, cap in (("search_table_rows", 160), ("search_library", 160), ("search_table_rows", 900)):
                start = perf_counter()
                result = call(tool, {"query": row["question"], "document": doc, "max_tokens": cap})
                elapsed = (perf_counter() - start) * 1000
                assert not result["isError"]
                raw = result["content"][0]["text"]
                data = result["structuredContent"]
                assert raw == encoded(data)
                records.append(
                    {
                        "id": row["id"],
                        "tool": tool,
                        "cap": cap,
                        "sourceTokens": tokens(data["evidence"]),
                        "mcpTextTokens": tokens(raw),
                        "serializedResultTokens": tokens(encoded(result)),
                        "milliseconds": elapsed,
                        "citationsOffered": len(data.get("tableCitations", [])),
                    }
                )
    summary = {}
    for tool, cap in sorted({(r["tool"], r["cap"]) for r in records}):
        group = [r for r in records if r["tool"] == tool and r["cap"] == cap]
        summary[f"{tool}/{cap}"] = {
            "n": len(group),
            **{k: mean(r[k] for r in group) for k in ("sourceTokens", "mcpTextTokens", "serializedResultTokens")},
            "medianLocalRoundTripMs": median(r["milliseconds"] for r in group),
        }
    result = {
        "sealedInputs": study.filehash(stage / "freeze.json"),
        "service": study.filehash(study.TRIAL / "service.py"),
        "sampling": "All 24 native table questions with original full-report scope. One pass on a shared machine.",
        "interpretation": "MCP text is the exact JSON in content[0].text. The full serialized result includes "
        "structuredContent as well. Neither measurement establishes what a particular model host will forward.",
        "summary": summary,
        "rows": records,
    }
    if output.exists():
        old = study.read(output)
        assert old["service"] == result["service"] and old["sealedInputs"] == result["sealedInputs"]
        for a, b in zip(old["rows"], records, strict=True):
            assert {k: v for k, v in a.items() if k != "milliseconds"} == {
                k: v for k, v in b.items() if k != "milliseconds"
            }
    else:
        study.qc.save(output, result)
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args()
    measure(opts.cache, opts.out)
