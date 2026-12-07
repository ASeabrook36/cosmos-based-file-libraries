"""Construct matched tool packets and verify all offered labels in an independent Office reader."""

import argparse
import json
import re
import tempfile
from pathlib import Path

from demo.frozen_transfer.packets import compact, render, token_count
from demo.row_header_trial.prepare import read, save, sha
from fli_demo.compact_table_citations_mcp import COMPACT_HELP, CitationAliases
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer
from fli_demo.row_header_citations_mcp import annotated_sources
from fli_demo.tabular_library_mcp import TabularServer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RECORD = ROOT / "records/table-citation-lab-20261206/native"
LIB = "public-office-citation-pilot"


def collect(target, *, fixture=HERE, reader=NativeTableCitationServer, library_id=LIB):
    originals = fixture / "originals"
    manifest = build(originals, target)
    corpus = target / "corpus"
    baseline = TabularServer(corpus)
    testing = reader(corpus, originals, library_id=library_id)
    opening = NativeTableCitationServer(corpus, originals, library_id=library_id)
    receipts, packets = [], []
    sample = {}
    try:
        for q in read(fixture / "questions.json"):
            # Each answer has an isolated registry; library and immutable index are shared.
            testing.citation_aliases = CitationAliases(testing.citation_aliases.reserved)
            args = {"query": q["question"]}
            plain = baseline.call("search_passages", args)
            rich = testing.call("search_passages", args)
            assert {k: v for k, v in rich.items() if k != "rowCitations"} == plain
            common = [compact(s) for s in plain["sources"]]
            visible = {(s["document"], n) for s in common for n in range(s["start_line"], s["end_line"] + 1)}
            notes = {k: v for k, v in plain.items() if k not in ("sources", "kind")}
            linked = [compact(s) for s in annotated_sources(rich)]
            targets, sources = {}, {}
            for doc, labels in rich.get("rowCitations", {}).items():
                for row, alias in labels.items():
                    binding = testing.call("bind_answer_citations", {"answer": f"[{alias}]"})
                    target_id = binding["citations"][alias]
                    opened = opening.call("open_row_citation", {"citation": alias, "binding": binding})
                    assert opened == testing.call("open_row_citation", {"citation": target_id})
                    assert opened["native"]["sha256"] == manifest["originals"][opened["native"]["file"]]["sha256"]
                    location = [(s["document"], s["start_line"]) for s in opened["sources"]]
                    assert all(s["end_line"] == s["start_line"] for s in opened["sources"])
                    assert set(location) <= visible and location[-1] == (doc, int(row))
                    targets[alias] = target_id
                    sources[alias] = [f"{d}:L{n}" for d, n in location]
                    if opened["native"]["file"] == q["file"] and opened["native"]["physicalRow"] in q["rows"]:
                        sample.setdefault(
                            q["file"], {"question": q["question"], "binding": binding, "reopened": opened}
                        )
            ids = [
                (d, n)
                for (d, n), token in testing.row_index.items()
                if testing.profiles[d][0] == q["file"]
                and testing.bindings[token].section == q["section"]
                and testing.bindings[token].physical_row in q["rows"]
            ]
            assert len(ids) == len(q["rows"])
            required = {(d, h) for d, n in ids for h in (*testing.bindings[testing.row_index[d, n]].headers, n)}
            required |= {(d, h) for d, _ in ids for h in q.get("additionalLines", [])}
            receipts.append(
                {
                    "id": q["id"],
                    "opened": len(targets),
                    "sameSources": True,
                    "requiredSnapshotLines": [f"{d}:L{n}" for d, n in sorted(required)],
                    "allRequiredReturned": required <= visible,
                    "targetRowsLabeled": sum(testing.row_index[d, n] in targets.values() for d, n in ids),
                }
            )
            for arm, rows in [("current", common), ("linked", linked)]:
                text = render(rows, notes)
                enabled = arm == "linked" and bool(targets)
                if enabled:
                    assert re.sub(
                        r"^\[(R[1-9][0-9]*)\] ", lambda m, ids=targets: "" if m[1] in ids else m[0], text, flags=re.M
                    ) == render(common, notes)
                    text = COMPACT_HELP + "\n\n" + text
                else:
                    assert text == render(common, notes)
                packets.append(
                    {
                        "id": q["id"],
                        "question": q["question"],
                        "arm": arm,
                        "packet": text,
                        "sources": common,
                        "metadata": notes,
                        "packetTokens": token_count(text),
                        "targets": targets if enabled else {},
                        "resolutions": sources if enabled else {},
                    }
                )
        code = ROOT / "src/fli_demo"
        names = [
            "native_table_citations_mcp.py",
            "compact_table_citations_mcp.py",
            "tabular_library_mcp.py",
            "worksheet_cell_receipts.py",
            "file_library_import.py",
        ]
        release = {
            "questionsSHA256": sha((fixture / "questions.json").read_bytes()),
            "code": {name: sha((code / name).read_bytes()) for name in names},
            "originals": manifest["originals"],
            "verifiedRows": len(testing.bindings),
            "queries": receipts,
        }
        return {"packets.json": packets, "packet-audit.json": release, "example-openings.json": sample}
    finally:
        for model in (testing, opening):
            model.close()
        baseline.library.db.close()
        if baseline.grid:
            baseline.grid.db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        outputs = collect(Path(temp) / "index")
    for name, data in outputs.items():
        out = RECORD / name
        if args.verify or out.exists():
            assert read(out) == data, f"{name} changed"
        else:
            save(out, data)
    print(json.dumps(outputs["packet-audit.json"]["queries"], indent=1))


if __name__ == "__main__":
    main()
