"""Seal the reader, generate matched packets, and reopen every issued citation against its original file."""

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.frozen_transfer import packets as previous  # noqa: E402

HERE = Path(__file__).resolve().parent
RECORD = ROOT / "records/row-header-trial-20261206"
MODULE = "row_header_citations_mcp.py"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def frozen(temp):
    previous.load_reader(temp)
    release = read(RECORD / "release.json")
    data = (RECORD / "reader-source.py.txt").read_bytes()
    assert sha(data) == release["rowCitationSourceSHA256"]
    assert sha((previous.RECORDS / "frozen-reader.tar.gz").read_bytes()) == release["baseArchiveSHA256"]
    (temp / "src/fli_demo" / MODULE).write_bytes(data)


def seal():
    code = (ROOT / "src/fli_demo" / MODULE).read_bytes()
    release = dict(
        baseArchive="../frozen-transfer-20261206/frozen-reader.tar.gz",
        baseArchiveSHA256=sha((previous.RECORDS / "frozen-reader.tar.gz").read_bytes()),
        rowCitationSourceSHA256=sha(code),
        protocolSHA256=sha((HERE / "protocol.md").read_bytes()),
    )
    if (RECORD / "release.json").exists():
        assert release == read(RECORD / "release.json"), "Release is already sealed"
        return
    (RECORD / "reader-source.py.txt").write_bytes(code)
    save(RECORD / "release.json", release)


def original_header(lines, row):
    """Independent check for the flat pipe tables used in these two holdouts (one-based)."""
    for index in range(row - 2, 0, -1):
        text = lines[index].strip()
        if not text or "|" not in text:
            break
        fields = text.strip("|").split("|")
        if all(re.fullmatch(r"\s*:?-{3,}:?\s*", field) for field in fields):
            return index
    raise AssertionError(f"No original table divider above row {row}")


def panel(folder, temp):
    from fli_demo.file_library_import import build, verify
    from fli_demo.row_header_citations_mcp import ROW_HELP, RowHeaderServer, annotated_sources
    from fli_demo.tabular_library_mcp import TabularServer

    originals = folder / "originals"
    target = temp / folder.name
    manifest = build(originals, target)
    assert manifest == verify(originals, target)
    corpus = target / "corpus"
    original = {p.name: p.read_text().splitlines() for p in corpus.glob("*.md")}
    baseline, linked, reopened = TabularServer(corpus), RowHeaderServer(corpus), RowHeaderServer(corpus)
    records, audits = [], []
    try:
        for q in read(folder / "gold.json"):
            qid, question = q["id"], q["question"]
            plain = baseline.call("search_passages", {"query": question})
            richer = linked.call("search_passages", {"query": question})
            assert {k: v for k, v in richer.items() if k != "rowCitations"} == plain
            common = [previous.compact(row) for row in plain["sources"]]
            notes = {k: v for k, v in plain.items() if k not in ("sources", "kind")}
            present = {(s["document"], n) for s in common for n in range(s["start_line"], s["end_line"] + 1)}
            resolved = {}
            for doc, refs in richer.get("rowCitations", {}).items():
                for number, token in refs.items():
                    row = int(number)
                    result = reopened.call("open_row_citation", {"citation": token})
                    assert result == linked.call("open_row_citation", {"citation": token})
                    head = original_header(original[doc], row)
                    spans = []
                    for s in result["sources"]:
                        assert s["document"] == doc and s["source_sha256"] == manifest["snapshots"][doc]["sha256"]
                        assert s["text"].splitlines() == original[doc][s["start_line"] - 1 : s["end_line"]]
                        spans.extend(range(s["start_line"], s["end_line"] + 1))
                    assert sorted(spans) == [head, row] and {(doc, head), (doc, row)} <= present
                    assert token not in resolved
                    resolved[token] = [f"{doc}:L{head}", f"{doc}:L{row}"]
            views = [previous.compact(row) for row in annotated_sources(richer)]
            for arm, view, ids in (("current", common, {}), ("linked", views, resolved)):
                text = previous.render(view, notes)
                if ids:
                    stripped = re.sub(
                        r"^\[(row-[a-z0-9-]+)\] ",
                        lambda m, issued=ids: "" if m[1] in issued else m[0],
                        text,
                        flags=re.M,
                    )
                    assert stripped == previous.render(common, notes), "Something other than citation labels changed"
                    assert all(f"[{token}]" in text for token in ids)
                    text = ROW_HELP + "\n\n" + text
                else:
                    assert text == previous.render(common, notes)
                records.append(
                    dict(
                        id=qid,
                        family=folder.name,
                        question=question,
                        arm=arm,
                        packet=text,
                        sources=common,
                        metadata=notes,
                        resolutions=ids,
                        packetTokens=previous.token_count(text),
                    )
                )
            audits.append({"id": qid, "checkedIssued": len(resolved), "sameSources": True})
    finally:
        for server in (baseline, linked, reopened):
            server.library.db.close()
            if server.grid:
                server.grid.db.close()
    return (
        records,
        audits,
        dict(
            originals=manifest["originals"],
            snapshots=manifest["snapshots"],
            goldHash=sha((folder / "gold.json").read_bytes()),
        ),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--seal", action="store_true")
    group.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if args.seal:
        seal()
        return
    if (RECORD / "packets.json").exists() and not args.verify:
        cli.error("Packets already exist; use --verify to replay the released trial")
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        frozen(base)
        rows, audits, libraries = [], [], {}
        for folder in sorted((HERE / "fixture").iterdir()):
            if not folder.is_dir() or not (folder / "gold.json").is_file():
                continue
            packets, checked, libraries[folder.name] = panel(folder, base)
            rows.extend(packets)
            audits.extend(checked)
        assert len(libraries) >= 2 and len(rows) >= 24 and len({r["id"] for r in rows}) * 2 == len(rows)
        inventory = dict(families=libraries, queries=audits)
        for name, item in (("packet-audit.json", inventory), ("packets.json", rows)):
            if args.verify:
                assert read(RECORD / name) == item
            else:
                save(RECORD / name, item)
        print(
            len(rows),
            "matched packets;",
            sum(a["checkedIssued"] for a in audits),
            "original row/header openings verified",
        )


if __name__ == "__main__":
    main()
