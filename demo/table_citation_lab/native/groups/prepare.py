"""Match dense individual versus complete-set Office evidence and independently scan each original group."""

import argparse
import re
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from demo.frozen_transfer.packets import compact, render, token_count
from demo.table_citation_lab.native import prepare as prior
from fli_demo.compact_table_citations_mcp import COMPACT_HELP, CitationAliases
from fli_demo.file_library_import import build
from fli_demo.native_source_excel import typed_display
from fli_demo.native_table_citations_groups import NativeComparisonServer, group_text
from fli_demo.native_table_citations_mcp import NativeTableCitationServer
from fli_demo.row_header_citations_mcp import annotated_sources

HERE = Path(__file__).resolve().parent
RECORD = prior.RECORD / "groups"
LIB = "native-complete-set-2026"


def suppressed(reader, q, packet):
    """A preregistered missing-chunk control; retain all other supplied original text in both arms."""
    remove = {
        (r.document, r.line)
        for r in reader.bindings.values()
        if reader.profiles[r.document][0] == q["file"]
        and r.section == q["section"]
        and r.physical_row == q["withholdRow"]
    }
    assert len(remove) == 1
    sources = []
    for s in packet["sources"]:
        doc = s["document"]
        keep = [n for n in range(s["start_line"], s["end_line"] + 1) if (doc, n) not in remove]
        spans = []
        for n in keep:
            if spans and spans[-1][-1] + 1 == n:
                spans[-1].append(n)
            else:
                spans.append([n])
        for span in spans:
            sources.append(reader.owners[doc, span[0]].evidence(span[0], span[-1]))
    labels = {
        doc: {n: a for n, a in rows.items() if (doc, int(n)) not in remove}
        for doc, rows in packet["rowCitations"].items()
    }
    return {"kind": packet["kind"], "sources": sources, "rowCitations": labels}


def collect(location):
    original = HERE / "originals"
    manifest = build(original, location)
    server = NativeComparisonServer(location / "corpus", original, library_id=LIB)
    reopen = NativeComparisonServer(location / "corpus", original, library_id=LIB)
    packets, audit = [], []
    try:
        for q in prior.read(HERE / "questions.json"):
            server.citation_aliases = CitationAliases(server.citation_aliases.reserved)
            dense = NativeTableCitationServer.call(server, "search_passages", {"query": q["question"]})
            if "withholdRow" in q:
                dense = suppressed(server, q, dense)
            server.group_labels = False
            current = server.offer(q["question"], dense)
            server.group_labels = True
            testing = server.offer(q["question"], dense)
            if "completeGroup" in testing:
                group = testing["completeGroup"]
                assert {k: v for k, v in group.items() if k != "citation"} == current["completeGroup"]
                wb = load_workbook(original / group["file"], read_only=True)
                try:
                    ws = wb[group["sheet"]]
                    doc = next(
                        r.document
                        for r in server.bindings.values()
                        if server.profiles[r.document][0] == q["file"] and r.section == q["section"]
                    )
                    header = server.profiles[doc][1]["headerRow"]
                    labels = [typed_display(c) for c in next(ws.iter_rows(min_row=header, max_row=header))]
                    col = labels.index(group["field"]) + 1
                    physical = [
                        row[0].row
                        for row in ws.iter_rows(min_row=header + 1, min_col=col, max_col=col)
                        if row[0].value is not None and typed_display(row[0]) == group["equals"]
                    ]
                    assert physical == group["nativeRows"] == q["rows"]
                finally:
                    wb.close()
            elif "completeGroup" in current:
                raise AssertionError("Unmatched group")
            common = [compact(s) for s in dense["sources"]]
            human = [compact(s) for s in annotated_sources(dense)]
            meta = {k: v for k, v in dense.items() if k not in {"rowCitations", "sources", "kind"}}
            visible = {(s["document"], n) for s in common for n in range(s["start_line"], s["end_line"] + 1)}
            bindings = [
                r
                for r in server.bindings.values()
                if server.profiles[r.document][0] == q["file"]
                and r.section == q["section"]
                and r.physical_row in q["rows"]
            ]
            assert len(bindings) == len(q["rows"])
            required = {(r.document, k) for r in bindings for k in (*r.headers, r.line)}
            audit.append(
                {
                    "id": q["id"],
                    "groupOffered": "completeGroup" in testing,
                    "originalRows": q["rows"],
                    "goldRowsReturned": sum((r.document, r.line) in visible for r in bindings),
                    "requiredSnapshotLines": [f"{doc}:L{n}" for doc, n in sorted(required)],
                    "matchedNativeRows": testing.get("completeGroup", {}).get("nativeRows", []),
                }
            )
            base = (COMPACT_HELP + "\n\n" if dense.get("rowCitations") else "") + render(human, meta)
            for arm, packet in [("individual", current), ("set", testing)]:
                targets, resolutions = {}, {}
                ids = [a for d in dense.get("rowCitations", {}).values() for a in d.values()]
                text = base
                metadata = dict(meta)
                if "completeGroup" in packet:
                    g = packet["completeGroup"]
                    text += "\n\n" + group_text(g)
                    metadata["completeGroup"] = {
                        k: v for k, v in g.items() if k not in {"citation", "individualCitations"}
                    }
                    if "citation" in g:
                        ids.append(g["citation"])
                for a in ids:
                    b = server.call("bind_answer_citations", {"answer": f"[{a}]"})
                    target = b["citations"][a]
                    opened = reopen.call("open_row_citation", {"citation": a, "binding": b})
                    assert opened == server.call("open_row_citation", {"citation": target})
                    spans = [(s["document"], s["start_line"]) for s in opened["sources"]]
                    assert set(spans) <= visible
                    targets[a] = target
                    resolutions[a] = [f"{d}:L{n}" for d, n in spans]
                packets.append(
                    {
                        "id": q["id"],
                        "question": q["question"],
                        "arm": arm,
                        "packet": text,
                        "sources": common,
                        "metadata": metadata,
                        "targets": targets,
                        "resolutions": resolutions,
                        "packetTokens": token_count(text),
                    }
                )
            control, treat = packets[-2:]
            assert control["sources"] == treat["sources"] and control["metadata"] == treat["metadata"]
            assert (
                re.sub(r" \[R\d+\] cites that complete set with its column headers\.$", "", treat["packet"])
                == control["packet"]
            )
        return {
            "packets.json": packets,
            "packet-audit.json": {
                "queries": audit,
                "originals": manifest["originals"],
                "verifiedNativeRows": len(server.bindings),
            },
        }
    finally:
        server.close()
        reopen.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    for filename, digest in prior.read(RECORD / "freeze.json").items():
        assert prior.sha((prior.ROOT / filename).read_bytes()) == digest
    with tempfile.TemporaryDirectory() as tmp:
        output = collect(Path(tmp) / "published")
    for name, data in output.items():
        path = RECORD / name
        if args.verify or path.exists():
            assert prior.read(path) == data
        else:
            prior.save(path, data)
    print([(q["id"], q["groupOffered"], q["goldRowsReturned"]) for q in output["packet-audit.json"]["queries"]])


if __name__ == "__main__":
    main()
