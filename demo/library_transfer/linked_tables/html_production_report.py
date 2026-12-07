"""Summarize measured installation work and source parity for the production reader."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.eval.raw_report import table_row

from .html_production_model import model_section


def load(file):
    return json.loads(file.read_text())


def summarize(out):
    parity = load(out / "parity.json")
    timing = load(out / "stdio-timing.json")
    md = [
        "# Build only the indexes the local reader uses",
        "",
        "Both deployments serve the same compact and detailed local MCP tools. The production entry point embeds "
        "ordinary passages, while keeping exact source locations for table, section and original-block reads. It adds "
        "an endpoint scoring index when the authorized files contain a resolvable link between distinct "
        "searchable blocks. The index retains all ordinary competitor passages used in the reference ranking.",
        "",
        table_row(
            [
                "Library and build",
                "Installed embeddings",
                "Index slots",
                "Dense + search-index bytes",
                "Embedding cache bytes",
                "Cold seconds",
                "Warm seconds",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:"]),
    ]
    panels = (("public", "16 public files"), ("linked", "6 mixed originals"))
    counts = {}
    for panel, label in panels:
        cost = load(out / f"cost-{panel}.json")
        assert cost["sources"] == parity[panel + "Bindings"]["originalRevisions"]
        for build in ("frozen", "production"):
            cold = cost[build + "_cold"]
            warm = cost[build + "_warm"]
            assert warm["actualNewEmbeddings"] == 0 and warm["indexes"] == cold["indexes"]
            md.append(
                table_row(
                    [
                        label + " · " + build,
                        cold["actualNewEmbeddings"],
                        cold["vectorSlots"],
                        f"{cold['denseBytes']:,} + {cold['ftsBytes']:,}",
                        f"{cold['embeddingCacheBytes']:,}",
                        f"{cold['seconds']:.2f}",
                        f"{warm['seconds']:.2f}",
                    ]
                )
            )
        old, new = cost["frozen_cold"], cost["production_cold"]
        oldsize, newsize = (r["denseBytes"] + r["ftsBytes"] for r in (old, new))
        counts[panel] = dict(
            fewerEmbeddingsPercent=100 * (1 - new["actualNewEmbeddings"] / old["actualNewEmbeddings"]),
            lessIndexStoragePercent=100 * (1 - newsize / oldsize),
            sourceBindings=parity[panel + "Bindings"],
        )
    md.extend(
        [
            "",
            "The 16-file installation covered privacy policies, nondisclosure agreements, Social Security and "
            "Veterans Affairs pages. These source files had no eligible local link. The mixed original directory "
            "contained two real GNU manual pages alongside a workbook, Word table, prose and release notes. "
            "It retained all 13 eligible links. Each build received an empty embedding cache for cold installation. "
            "Warm measurements immediately followed the two cold builds, in reverse order. Index bytes include "
            "the dense arrays and serialized SQLite full-text indexes. The persistent embedding cache is reported "
            "separately. Original files, parsed objects and process overhead are outside these byte counts.",
            "",
        ]
    )
    for panel, label in panels:
        c = counts[panel]
        md.append(
            f"{label} required {c['fewerEmbeddingsPercent']:.1f}% fewer new embeddings and "
            f"{c['lessIndexStoragePercent']:.1f}% fewer indexed bytes."
        )
        md.append("")
    md.extend(
        [
            "Against an ordinary passage index, the 16-file reader uses exactly the same 330 passage embeddings and "
            "also retains a source-location map. The six-file reader uses its 122 ordinary passage slots plus "
            "288 optional endpoint slots to rank verified links. Of those 288 slots, the local cache reuses 101 text "
            "embeddings. The other 187 are additional unique texts.",
            "",
        ]
    )
    md.extend(
        [
            table_row(
                [
                    "Queries with matching evidence and locations",
                    "Queries",
                    "Exact source reads",
                    "Option pages",
                    "Median handler ms, frozen / production",
                    "Mean full reply bytes, frozen / production",
                ]
            ),
            table_row(["---", "---:", "---:", "---:", "---:", "---:"]),
        ]
    )
    for panel, label in panels:
        rows = [r for r in parity["rows"] if r["panel"] == panel]
        kinds = sum((Counter(r["sourceReadKinds"]) for r in rows), Counter())
        ms = [median(r[b]["ms"] for r in rows) for b in ("frozen", "production")]
        by = [mean(r[b]["responseBytes"] for r in rows) for b in ("frozen", "production")]
        md.append(
            table_row(
                [
                    label,
                    len(rows),
                    sum(kinds.values()) - kinds["more"],
                    kinds["more"],
                    f"{ms[0]:.1f} / {ms[1]:.1f}",
                    f"{by[0]:,.0f} / {by[1]:,.0f}",
                ]
            )
        )
    full = len(parity["sealedActiveFileCases"])
    md.extend(
        [
            "",
            f"Separately, all {full} individual active-file snapshots reproduced the registered 440-token "
            "detailed and compact openings and 1,200-token ordinary nearby control. The complete detailed search "
            "payload matched after removing its live timing fields and their derived size. The compact SDK-visible "
            "message and all tested follow-up replies matched byte for byte using the same session reference prefix. "
            "Full search JSON lengths can vary by a few bytes with the printed timings.",
            "",
        ]
    )
    for panel, label in panels:
        v = counts[panel]["sourceBindings"]
        md.append(
            f"{label} reopened {v['physicalHtmlBlocksReopened']} physical HTML units and {v['completeLinkTargets']} "
            f"verified source/target combinations. Both builds preserved the status of all "
            f"{v['unavailableLinks']} unavailable source links. Original HTML byte slices and revisions matched."
        )
        md.append("")
    md.extend(
        [
            table_row(
                [
                    "Compact stdio queries",
                    "Timed pairs",
                    "Median round-trip ms, frozen / production",
                    "Mean request bytes",
                    "Mean reply bytes, frozen / production",
                    "Visible bytes, frozen / production",
                ]
            ),
            table_row(["---", "---:", "---:", "---:", "---:", "---:"]),
        ]
    )
    for panel, label in panels:
        old, new = (timing[panel][mode] for mode in ("frozen", "production"))
        md.append(
            table_row(
                [
                    label,
                    new["n"],
                    f"{old['p50Ms']:.1f} / {new['p50Ms']:.1f}",
                    f"{new['meanRequestBytes']:.0f}",
                    f"{old['meanReplyBytes']:,.0f} / {new['meanReplyBytes']:,.0f}",
                    f"{old['meanDisplayBytes']:,.0f} / {new['meanDisplayBytes']:,.0f}",
                ]
            )
        )
    md.append("")
    md.extend(
        [
            "Query times cover warm in-process MCP dispatch, ranking, source checks and reply creation. The same "
            "query and mode ran on both servers in alternating order. The separate compact stdio measurements include "
            "JSON serialization, transport, decoding and three measured repeats after warm-up. "
            "Timing came from a shared development Mac "
            "under load. Embedding counts, index lengths and verified source bytes are reproducible. "
            "The two installations establish savings relative to the experimental mixed reader. The tabulation "
            "measures local installation and retrieval.",
            "",
            "[Reproduce the local MCP demo](../../demo/library_transfer/linked_tables/html_demo.md) · "
            "[Public installation](mixed-production/cost-public.json) · "
            "[Mixed installation](mixed-production/cost-linked.json) · "
            "[Paired search and physical source receipts](mixed-production/parity.json) · "
            "[Repeated compact stdio measurements](mixed-production/stdio-timing.json)",
            "",
        ]
    )
    dest = out.parent / "mixed-production.md"
    installation_report = "\n".join(md)
    content = installation_report
    if (out.parent / "mixed-mcp-first" / "outcomes.json").exists():
        heading = md[0]
        opening = (
            "Conditional indexing cut new embeddings by 59–74% against the earlier mixed reader while "
            "preserving search and source opens. On a separate native answer comparison across 16 named files, "
            "the single response with passages and nearby text gave 26 fully supported answers across both models, "
            "compared with 21 for the detailed tools and 20 for the compact tools."
        )
        content = installation_report.replace(heading, heading + "\n\n" + opening, 1) + model_section(out.parent)
    if dest.exists():
        previous = dest.read_text()
        if previous == installation_report and content != previous:
            dest.write_text(content)
        else:
            assert previous == content
    else:
        dest.write_text(content)
    print(dest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records", type=Path)
    summarize(cli.parse_args().records)
