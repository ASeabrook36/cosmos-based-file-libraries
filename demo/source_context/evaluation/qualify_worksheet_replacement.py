"""Test same-filename Census replacement, rollback, and concurrent live MCP readers without cloud services."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path

from benchmark_worksheet_store import native_evidence
from qualify_stored_worksheet_mcp import EXACT, HERE, ROOT, digest, packet_sha, rpc

from fli_demo.file_library_import import build
from fli_demo.section_mcp import PROTOCOL
from fli_demo.worksheet_cells_mcp import CellServer
from fli_demo.worksheet_store import WorksheetStore, compile_grid

FILE = "population-change.xlsx"
DOC = FILE + ".md"
SQL_SCOPE = "revision-test"
QUERY = "In population-change.xlsx, what annual and cumulative changes are printed for South Dakota?"
EXACT_ARGS = {"row": "South Dakota", "workbooks": [DOC], "columns": ["P", "R"]}
SOURCE = {
    "2023": HERE / "public_census/earlier_editions/originals/NST-EST2023-CHG.xlsx",
    "2025": HERE / "libraries/census/originals/census25-chg.xlsx",
}
STALE = "Requested worksheet revision is no longer active"


def prepare(root, year, path):
    base = root / year
    originals = base / "originals"
    originals.mkdir(parents=True)
    copy = originals / FILE
    shutil.copyfile(path, copy)
    view = base / "library"
    build(originals, view)
    source, revision, _, _ = compile_grid(copy)
    groups, context, canonical, _ = native_evidence(path)
    (body,) = groups["south dakota"]
    assert canonical["workbookSHA256"] == source["workbookSHA256"] == digest(copy.read_bytes())
    assert canonical["sourceSHA256"] == source["sourceSHA256"] == digest((view / "corpus" / DOC).read_bytes())
    assert canonical["worksheet"] == source["worksheet"] and body["nativeRow"] == 52
    reader = CellServer(view / "corpus")
    try:
        core = reader.call(EXACT, EXACT_ARGS)
        full = reader.call(EXACT, {k: v for k, v in EXACT_ARGS.items() if k != "columns"})
    finally:
        reader.library.db.close()
    slots = [(v["cell"], v["value"], list(zip(v["headerCells"], v["headers"], strict=True))) for v in core["cells"]]
    for col, (address, value, trail) in zip(("P", "R"), slots, strict=True):
        raw = body["values"][col]
        assert (address, value, trail) == (
            raw["address"],
            raw["value"],
            [(h["range"], h["text"]) for h in raw["headerPath"]],
        )
    assert [v[1] for v in slots] == (["29", "21"] if year == "2023" else ["7984", "48438"])
    return {
        "year": year,
        "originals": originals,
        "file": copy,
        "view": view,
        "revision": revision,
        "source": source,
        "context": context,
        "core": core,
        "allCells": full["cells"],
        "reportedCells": core["cells"],
        "lines": (view / "corpus" / DOC).read_bytes().decode().splitlines(keepends=True),
    }


def replace_file(live, source):
    staged = live.with_suffix(".incoming")
    shutil.copyfile(source, staged)
    os.replace(staged, live)
    assert digest(live.read_bytes()) == digest(source.read_bytes())


class Client:
    def __init__(self, proc, edition, name):
        self.proc, self.edition, self.name = proc, edition, name
        self.sequence = 2
        self.exact_calls = 0
        self.counts = Counter()

    def observe(self, method, wanted=None):
        self.sequence += 1
        e = self.edition
        args = {"query": QUERY}
        if method == EXACT:
            self.exact_calls += 1
            args = EXACT_ARGS.copy()
            if self.exact_calls % 2 == 0:
                args["expected_revision"] = e["revision"]
        result, _ = rpc(self.proc, self.sequence, "tools/call", {"name": method, "arguments": args})
        if result["isError"]:
            assert result == {"content": [{"type": "text", "text": STALE}], "isError": True}, result
            state = "stale"
        else:
            p = result["structuredContent"]
            assert json.loads(result["content"][0]["text"]) == p
            if method == EXACT:
                assert {k: v for k, v in p.items() if k != "worksheetStore"} == e["core"]
                store = p["worksheetStore"]
            else:
                store = p["storedWorksheet"]
                assert store["cells"] == e["allCells"]
            assert store["source"] == e["source"] and store["revision"] == e["revision"]
            assert store["document"] == DOC and store["library"] == SQL_SCOPE and store["context"] == e["context"]
            visible = set()
            for row in p["sources"]:
                assert row["document"] == DOC and row["source_sha256"] == e["source"]["sourceSHA256"]
                a, b = row["start_line"], row["end_line"]
                assert row["text"] == "".join(e["lines"][a - 1 : b]) and row["citation"] == f"{DOC}:L{a}-L{b}"
                visible.update(range(a, b + 1))
            assert {2, 3, 4, 5, 52, 71} <= visible
            state = e["year"]
        if wanted is not None:
            expected = e["year"] if e["year"] == wanted else "stale"
            assert state == expected, (self.name, wanted, state)
        self.counts[f"{method}/{state}"] += 1
        return state


@contextmanager
def client(folder, db, edition, label):
    proc = subprocess.Popen(
        [
            sys.executable,
            str(HERE / "ask.py"),
            str(folder),
            "--worksheet-store",
            str(db),
            "--worksheet-library",
            SQL_SCOPE,
            "--serve",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        reply, _ = rpc(
            proc,
            1,
            "initialize",
            {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "revision-check", "version": "1"}},
        )
        assert reply["protocolVersion"] == PROTOCOL
        rpc(proc, None, "notifications/initialized", {})
        tools, _ = rpc(proc, 2, "tools/list", {})
        exact = next(t for t in tools["tools"] if t["name"] == EXACT)
        assert exact["inputSchema"]["properties"]["workbooks"]["items"]["enum"] == [DOC]
        yield Client(proc, edition, label)
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        assert proc.returncode == 0 and not proc.stderr.read()
        proc.stdout.close()
        proc.stderr.close()


def db_fingerprint(db):
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT pk,id,digest,body FROM item ORDER BY pk,id").fetchall()
        assert all(digest(body) == stored for _, _, stored, body in rows)
    return {"items": len(rows), "itemIdentityAndContentHash": packet_sha([row[:3] for row in rows])}


def paused_publish(db, path, expected, inject, paused, resume):
    """Observe ordinary SQLite execution; pause immediately before updating the active pointer."""
    writer = WorksheetStore(db)
    try:
        if inject:
            # Only this scratch writer connection sees the abort. Existing API owns the write transaction.
            writer.db.execute("""CREATE TEMP TRIGGER inject_abort BEFORE INSERT ON item
            WHEN NEW.id='active' BEGIN SELECT RAISE(ABORT,'injected last-write failure'); END""")
        counted = {}
        initial_writes = writer.db.total_changes

        def trace(sql):
            if sql.startswith("INSERT OR REPLACE INTO item") and not paused.is_set():
                assert writer.db.in_transaction
                counted["newImmutableItemsInOpenTransaction"] = writer.db.total_changes - initial_writes
                paused.set()
                if not resume.wait(15):
                    writer.db.interrupt()

        writer.db.set_trace_callback(trace)
        try:
            revision = writer.publish(path, expected_revision=expected)
        except sqlite3.IntegrityError as exc:
            assert inject and str(exc) == "injected last-write failure"
            return {"rolledBack": True, **counted}
        assert not inject
        return {"rolledBack": False, "publishedRevision": revision, **counted}
    finally:
        writer.close()


def round_of_reads(pool, clients, wanted):
    def run(c):
        return [c.observe(method, wanted) for method in (EXACT, "search_passages")]

    states = [s for out in pool.map(run, clients) for s in out]
    return dict(sorted(Counter(states).items()))


def transition(pool, clients, editions, db, live, old, new, native_first, inject, swap_while_held):
    before = db_fingerprint(db)
    if native_first:
        replace_file(live, editions[new]["file"])
    paused, resume = threading.Event(), threading.Event()
    job = pool.submit(
        paused_publish,
        db,
        live if native_first else editions[new]["file"],
        editions[old]["revision"],
        inject,
        paused,
        resume,
    )
    assert paused.wait(10), "Writer failed to reach the last active-pointer write"
    held_new_original = []
    try:
        assert db_fingerprint(db) == before
        if swap_while_held:
            assert native_first and not inject
            replace_file(live, editions[old]["file"])
            with client(live.parent, db, editions[old], "fresh-during-staged-replacement") as fresh:
                held_new_original = [fresh.observe(m, old) for m in (EXACT, "search_passages")]
        held = round_of_reads(pool, clients, old)
        # All readers and the controller start the commit-race phase at one barrier.
        start = threading.Barrier(len(clients) + 1)

        def during(c):
            start.wait(10)
            return [c.observe(EXACT if n % 2 == 0 else "search_passages") for n in range(12)]

        reading = [pool.submit(during, c) for c in clients]
        start.wait(10)
    finally:
        resume.set()
    committed = job.result(timeout=20)
    racing = Counter(s for f in reading for s in f.result(timeout=20))
    assert committed["newImmutableItemsInOpenTransaction"] >= 0
    if before["items"] == 59 and new == "2025":
        assert committed["newImmutableItemsInOpenTransaction"] == 58
    if inject:
        assert committed["rolledBack"] and db_fingerprint(db) == before
        active = old
    else:
        assert committed["publishedRevision"] == editions[new]["revision"]
        active = new
    after = round_of_reads(pool, clients, active)
    # Probe the actual live source folder before bringing the filesystem and published generation back together.
    live_edition = new if native_first and not swap_while_held else old
    with client(live.parent, db, editions[live_edition], "fresh-live-before-alignment") as fresh:
        between = [fresh.observe(m, active) for m in (EXACT, "search_passages")]
    replace_file(live, editions[active]["file"])
    with client(live.parent, db, editions[active], "fresh-live-aligned") as fresh:
        aligned = [fresh.observe(m, active) for m in (EXACT, "search_passages")]
    return active, {
        "from": old,
        "candidate": new,
        "publicationOrder": "original first" if native_first else "store first",
        "injectedLastWriteFailure": inject,
        "sqliteWrite": committed,
        "originalReplacedAgainWhileWriterHeld": swap_while_held,
        "freshReadDuringStagedFileReplacement": held_new_original,
        "allPriorItemBodiesUnchangedToIndependentReaderAtBarrier": True,
        "priorWhileWriterHeld": held,
        "commitRace": dict(sorted(racing.items())),
        "afterCommitOrRollback": after,
        "liveOriginalEditionBeforeAlignment": live_edition,
        "freshLiveReadBeforeAlignment": between,
        "freshLiveReadAfterAlignment": aligned,
        "databaseBefore": before,
        "databaseAfter": db_fingerprint(db),
    }


def run(tmp):
    e = {k: prepare(tmp, k, v) for k, v in SOURCE.items()}
    live = tmp / "live-originals" / FILE
    live.parent.mkdir()
    replace_file(live, e["2023"]["file"])
    db = tmp / "store.sqlite"
    writer = WorksheetStore.create(db, "shared", SQL_SCOPE)
    try:
        assert writer.publish(live) == e["2023"]["revision"]
    finally:
        writer.close()
    rows = []
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=7) as pool:
        clients = [
            stack.enter_context(client(path, db, e[year], name))
            for name, year, path in [
                ("2023-raw-live", "2023", live.parent),
                ("2023-imported", "2023", e["2023"]["view"]),
                ("2025-raw", "2025", e["2025"]["originals"]),
                ("2025-imported", "2025", e["2025"]["view"]),
            ]
        ]
        initial = round_of_reads(pool, clients, "2023")
        active = "2023"
        for target, native_first, failure, swap_while_held in [
            ("2025", True, True, False),
            ("2025", True, False, True),
            ("2023", False, False, False),
            ("2025", False, False, False),
            ("2023", True, False, False),
            ("2025", True, False, False),
            ("2023", False, False, False),
        ]:
            active, log = transition(pool, clients, e, db, live, active, target, native_first, failure, swap_while_held)
            rows.append(log)
        before = db_fingerprint(db)
        writer = WorksheetStore(db)
        try:
            try:
                writer.publish(e["2025"]["file"], expected_revision=e["2025"]["revision"])
            except ValueError as ex:
                assert str(ex) == "Active worksheet revision changed before publication"
            else:
                raise AssertionError("A stale expected generation was accepted")
        finally:
            writer.close()
        assert active == "2023" and db_fingerprint(db) == before
        final = round_of_reads(pool, clients, active)
        by_client = {c.name: dict(sorted(c.counts.items())) for c in clients}
        explicit_versions = sum(c.exact_calls // 2 for c in clients)
    agg = Counter()
    for counts in by_client.values():
        for name, n in counts.items():
            agg[name.split("/")[1]] += n
    for row in rows:
        agg.update(row["freshReadDuringStagedFileReplacement"])
        agg.update(row["freshLiveReadBeforeAlignment"])
        agg.update(row["freshLiveReadAfterAlignment"])
    material = {
        k: {field: v[field] for field in ("source", "revision", "context", "reportedCells")} for k, v in e.items()
    }
    return {
        "schema": "fli.concurrent-worksheet-replacement.v1",
        "logicalFile": FILE,
        "logicalLibrary": SQL_SCOPE,
        "originals": {
            k: {"path": str(v.relative_to(ROOT)), "sha256": digest(v.read_bytes())} for k, v in SOURCE.items()
        },
        "editionProof": material,
        "residency": (
            "Four persistent independent MCP processes, two per edition. Two fresh raw-folder processes "
            "per transition and one additional raw-folder process during a staged replacement."
        ),
        "mechanism": (
            "Source byte replacements use os.replace. The public publish API stages immutable rows and "
            "shared headers in one SQLite transaction. The harness holds the final active-pointer statement while "
            "readers run, then releases the writer and four reader streams."
        ),
        "oracle": (
            "Both source files were opened independently at native coordinates. Exact-call core packets match "
            "the original cell tool. Natural searches return all of the pinned row's verified cells. Every source "
            "slice, original SHA, worksheet, header path, scope, title and release line agrees."
        ),
        "sqliteVersion": sqlite3.sqlite_version,
        "explicitClientRevisionExactReads": explicit_versions,
        "initial": initial,
        "transitions": rows,
        "final": final,
        "staleWriterCASRejectedWithIdenticalDatabase": True,
        "persistentClientResults": by_client,
        "allToolOutcomes": dict(sorted(agg.items())),
        "totalObservedMCPCalls": sum(agg.values()),
        "unexpectedErrors": 0,
        "mixedEditionResponses": 0,
        "codeSHA256": {
            str(p.relative_to(ROOT)): digest(p.read_bytes())
            for p in [
                Path(__file__).resolve(),
                HERE / "ask.py",
                ROOT / "src/fli_demo/worksheet_store.py",
                ROOT / "src/fli_demo/stored_worksheet_reader.py",
                ROOT / "src/fli_demo/named_table_scopes.py",
                HERE / "evaluation/qualify_stored_worksheet_mcp.py",
                HERE / "evaluation/benchmark_worksheet_store.py",
            ]
        },
        "providerCalls": 0,
        "azureCalls": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fli-worksheet-revision-check-") as directory:
        first, confirm = [run(Path(directory) / str(i)) for i in (1, 2)]

    def deterministic_stages(result):
        return [{k: v for k, v in step.items() if k != "commitRace"} for step in result["transitions"]]

    assert deterministic_stages(first) == deterministic_stages(confirm)
    assert first["editionProof"] == confirm["editionProof"]
    assert first["totalObservedMCPCalls"] == confirm["totalObservedMCPCalls"] == 494
    counts = Counter(first["allToolOutcomes"]) + Counter(confirm["allToolOutcomes"])
    report = {
        "schema": "fli.repeated-concurrent-worksheet-replacement.v1",
        "independentScratchRuns": 2,
        "callsAcrossRuns": sum(counts.values()),
        "outcomesAcrossRuns": dict(sorted(counts.items())),
        "mixedEditionResponsesAcrossRuns": 0,
        "unexpectedErrorsAcrossRuns": 0,
        "deterministicStagingAndRollbackResultsIdentical": True,
        "deterministicStageSHA256": packet_sha(deterministic_stages(first)),
        "primary": first,
        "confirmation": {
            key: confirm[key]
            for key in [
                "totalObservedMCPCalls",
                "allToolOutcomes",
                "persistentClientResults",
                "explicitClientRevisionExactReads",
                "staleWriterCASRejectedWithIdenticalDatabase",
            ]
        },
        "confirmationCommitRaceOutcomes": [tr["commitRace"] for tr in confirm["transitions"]],
        "providerCalls": 0,
        "azureCalls": 0,
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(report["callsAcrossRuns"], report["outcomesAcrossRuns"])
