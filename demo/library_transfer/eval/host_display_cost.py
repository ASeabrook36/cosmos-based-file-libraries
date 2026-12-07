"""Measure reversible agent display on the same real MCP calls in ordinary and structured search."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter_ns

from demo.library_transfer.eval import study
from demo.library_transfer.eval.service_parity import client
from demo.library_transfer.mcp_display import GUIDE, AgentView, normalize
from demo.library_transfer.reader.engine import tokens
from fli_demo.section_mcp import encoded


def run(panel, cache, output):
    stage = study.root_for(panel)
    design, rows = study.verify_seal(stage)
    corpus = study.ROOT / design["fixture"] / "corpus"
    records = []
    for strategy in ("nearby", "source_context"):
        with client(corpus, strategy, cache) as call:
            for qid, row in rows.items():
                table = panel == "native-financial-rows"
                args = {"query": row["question"]}
                tool = "search_library"
                if table:
                    args.update(document=row["table_first900"]["sources"][0]["document"], max_tokens=160)
                    if strategy == "source_context":
                        tool = "search_table_rows"
                result = call(tool, args)
                assert not result["isError"]
                data, raw = result["structuredContent"], result["content"][0]["text"]
                host = AgentView()
                start = perf_counter_ns()
                view = host.render(data)
                duration = perf_counter_ns() - start
                assert normalize(host.expand(view)) == normalize(data) and view["evidence"] == data["evidence"]
                for item in view["documents"]:
                    args = {"document": item["file"], "revision": item["revision"]}
                    assert host.arguments("list_sections", args) in data["documents"]
                    for member in item.get("tables", {}).values():
                        for alias in member.values():
                            original = host.arguments("open_table_citation", {"citation": alias})
                            assert any(original["citation"] == b["citation"] for b in data["tableCitations"])
                first = tokens(GUIDE + "\n" + encoded(view))
                records.append(
                    {
                        "id": qid,
                        "strategy": strategy,
                        "source": tokens(data["evidence"]),
                        "original": tokens(raw),
                        "compact": tokens(encoded(view)),
                        "withFirstUseGuide": first,
                        "renderNs": duration,
                    }
                )
    by = defaultdict(list)
    for row in records:
        by[row["strategy"]].append(row)
    summary = {
        s: {k: mean(r[k] for r in group) for k in ("source", "original", "compact", "withFirstUseGuide", "renderNs")}
        for s, group in by.items()
    }
    path = output / (panel + ".json")
    result = {
        "sourceDesign": study.filehash(stage / "design.json"),
        "host": study.filehash(study.TRIAL / "mcp_display.py"),
        "panel": panel,
        "summary": summary,
        "rows": records,
    }
    if path.exists():
        prior = study.read(path)
        assert all(prior[k] == result[k] for k in ("sourceDesign", "host", "panel"))
        for previous, current in zip(prior["rows"], records, strict=True):
            assert all(current[k] == v for k, v in previous.items() if k != "renderNs")
    else:
        study.qc.save(path, result)
    print(panel, summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panels", nargs="+", required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for panel in args.panels:
        run(panel, args.cache, args.out)
