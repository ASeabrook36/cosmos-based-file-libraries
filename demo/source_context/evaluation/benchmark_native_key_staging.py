"""Replay an interrupted full workbook replacement and time the first actual MCP stdio tool result."""

import argparse
import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from benchmark_native_key_store import summary
from openpyxl import load_workbook

from fli.errors import ApiError
from fli_demo.native_key_buckets import SmallBucketStore
from fli_demo.native_key_records import NativePlan
from fli_demo.native_key_staging import StagedPublication
from fli_demo.native_source import sha
from fli_demo.native_source_audit import underlying

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "demo/section_discovery/evaluation"))
from mcp_client import LibraryClient  # noqa: E402


def elapsed(t):
    return round((time.perf_counter_ns() - t) / 1e6, 4)


def cli(root):
    return [
        sys.executable,
        "-m",
        "fli_demo.native_key_cli",
        "--store",
        str(root),
        "--library",
        "gsa",
        "--layout",
        "buckets4096",
    ]


def command(cmd):
    return json.loads(subprocess.run(cmd, capture_output=True, check=True, timeout=60).stdout)


def row(store, year):
    return store.lookup("ZIP", "00501", agent="audit", fiscal_year=year)


def native_expected(packet, original):
    assert packet["match"]["complete"] and packet["match"]["matchedRows"] == 1
    data = next(s for s in packet["sources"] if s["nativeLocation"]["role"] == "data")
    header = next(s for s in packet["sources"] if s["nativeLocation"]["role"] == "header")
    doc_sha = sha(original.read_bytes())
    assert all(s["nativeLocation"]["sourceSHA256"] == doc_sha for s in packet["sources"])
    book = load_workbook(original, read_only=True)
    try:
        ws = book[data["nativeLocation"]["sheet"]]
        assert data["nativeLocation"]["range"] == "A2:T2" and header["nativeLocation"]["range"] == "A1:T1"
        labels, values = [[underlying(c) for c in r] for r in ws.iter_rows(min_row=1, max_row=2)]
        assert [(x["label"], x["value"]) for x in packet["boundCells"][0]["cells"]] == list(
            zip(labels, values, strict=True)
        )
        assert values[5] == "00501"
    finally:
        book.close()
    return {
        "file": original.name,
        "sha256": doc_sha,
        "sheet": ws.title,
        "data": data["nativeLocation"]["range"],
        "header": header["nativeLocation"]["range"],
        "verifiedCellCount": len(values),
        "printedZIP": values[5],
        "firstLodgingMonth": [labels[7], values[7]],
    }


class ExactClient(LibraryClient):
    def __init__(self, cmd):
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1
        )
        self.sequence = 0


def first_answer(root, expected, n, year):
    prefix = cli(root)
    query = {"field": "ZIP", "value": "00501", "fiscal_year": year}
    timings = {
        k: []
        for k in (
            "cliThroughExit",
            "mcpInitialize",
            "mcpInitializeAndList",
            "mcpThroughFirstToolResult",
            "mcpThroughCleanExit",
            "warmStdioToolCall",
        )
    }
    successes = 0
    rand = random.Random(20261203)
    for _ in range(n):
        order = ["cli", "mcp"]
        rand.shuffle(order)
        for arm in order:
            t = time.perf_counter_ns()
            if arm == "cli":
                packet = command(prefix + ["lookup", "ZIP", "00501", "--fiscal-year", str(year), "--agent", "audit"])
                timings["cliThroughExit"].append(elapsed(t))
                assert packet.pop("localPointReads") and packet == expected
                continue
            client = ExactClient(prefix + ["serve", "--agent", "audit"])
            try:
                init = client.request(
                    "initialize",
                    {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "native-key-point-read-benchmark", "version": "1"},
                    },
                )
                assert init["protocolVersion"] == "2025-06-18"
                timings["mcpInitialize"].append(elapsed(t))
                client.send({"method": "notifications/initialized"})
                tools = client.request("tools/list", {})["tools"]
                assert len(tools) == 1 and tools[0]["name"] == "lookup_rows" and tools[0]["annotations"]["readOnlyHint"]
                timings["mcpInitializeAndList"].append(elapsed(t))
                packet = client.call("lookup_rows", query)
                timings["mcpThroughFirstToolResult"].append(elapsed(t))
                assert packet == expected
                successes += 1
            finally:
                client.close()
            timings["mcpThroughCleanExit"].append(elapsed(t))
    client = ExactClient(prefix + ["serve", "--agent", "audit"])
    try:
        client.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}})
        client.send({"method": "notifications/initialized"})
        client.request("tools/list", {})
        for _ in range(200):
            t = time.perf_counter_ns()
            packet = client.call("lookup_rows", query)
            timings["warmStdioToolCall"].append(elapsed(t))
            assert packet == expected
    finally:
        client.close()
    return {
        "milliseconds": {k: summary(v) for k, v in timings.items()},
        "coldCompletePacketsEqualCLI": successes,
        "warmCompletePacketsEqualCLI": 200,
    }


def run(root, native, originals, repetitions):
    t = time.perf_counter_ns()
    first = NativePlan.build(native, "zip26.xlsx", originals)
    static = NativePlan.build(native, "rates26.xlsx", originals)
    second = NativePlan.build(native, "zip27.xlsx", originals)
    parse_ms = elapsed(t)
    store = SmallBucketStore.create(root, "gsa")

    def other_digest():
        h = store._head("master")
        records = store.db.execute("SELECT id,digest FROM exact_item WHERE doc='master' ORDER BY id")
        return sha(json.dumps([h, [list(r) for r in records]], sort_keys=True).encode())

    try:
        store.publish("annual", first, expected_generation=0)
        store.publish("master", static, expected_generation=0)
        unrelated = other_digest()
        prior = row(store, 2026)
        old = native_expected(prior, originals / "zip26.xlsx")
        handle = prior["match"]["rows"][0]["handle"]
        t = time.perf_counter_ns()
        paused = command(
            cli(root)
            + [
                "stage",
                str(native),
                "zip27.xlsx",
                "--document-id",
                "annual",
                "--originals",
                str(originals),
                "--expected-generation",
                "1",
                "--batches",
                "3",
                "--batch-size",
                "80",
            ]
        )["annual"]
        initial_ms = elapsed(t)
        assert paused["state"] == "pending" and paused["generation"] == 2 and paused["nextItem"] == 240
        assert row(store, 2026) == prior and row(store, 2027)["match"]["matchedRows"] == 0
        assert store.resolve(handle, agent="audit")["nativeRow"] == 2
        t = time.perf_counter_ns()
        stage = StagedPublication(store, "annual", second)
        ticket = stage.reserve(expected_generation=1)
        resume_ms = elapsed(t)
        assert paused["planSHA256"] == stage.seal and stage.collect() == 0
        assert stage.batch(ticket, offset=0)["replayed"]
        try:
            stage.activate(ticket)
        except ValueError as e:
            assert "verified complete" in str(e)
        else:
            raise AssertionError("A partial generation became active")
        timings, counts, sizes = [], [], []
        offset = paused["nextItem"]
        while offset < len(stage.ids):
            t = time.perf_counter_ns()
            result = stage.batch(ticket, offset=offset)
            timings.append(elapsed(t))
            counts.append(result["created"])
            sizes.append(result["payloadBytes"])
            assert offset < result["next"] and result["next"] - offset == result["created"]
            offset = result["next"]
        assert row(store, 2026) == prior
        t = time.perf_counter_ns()
        stage.certify(ticket)
        certify_ms = elapsed(t)
        assert row(store, 2026) == prior and other_digest() == unrelated
        t = time.perf_counter_ns()
        stage.activate(ticket)
        commit_ms = elapsed(t)
        assert row(store, 2026)["match"]["matchedRows"] == 0
        fresh = row(store, 2027)
        new = native_expected(fresh, originals / "zip27.xlsx")
        assert stage.reserve(expected_generation=1).already_active
        try:
            store.resolve(handle, agent="audit")
        except ApiError as e:
            assert e.code == "document_changed"
        else:
            raise AssertionError("An old source handle remained live")
        t = time.perf_counter_ns()
        removed = stage.collect()
        collect_ms = elapsed(t)
        assert removed > 0 and other_digest() == unrelated
        full_root = root / "fresh-stdio"
        full = SmallBucketStore.create(full_root, "gsa")
        try:
            for p in (
                first,
                static,
                second,
                NativePlan.build(native, "rates27.xlsx", originals),
                NativePlan.build(native, "breakdown.docx", originals),
            ):
                full.publish(p.source, p)
            full_packet = row(full, 2026)
            assert native_expected(full_packet, originals / "zip26.xlsx") == old
            stdio = first_answer(full_root, full_packet, repetitions, 2026)
        finally:
            full.close()
        return {
            "sourceManifestSHA256": sha((native / "provenance/manifest.json").read_bytes()),
            "layout": "4096 root hash buckets",
            "replacement": {"before": old, "after": new, "stableDocumentId": "annual"},
            "pausedWriterFreshCLI": paused,
            "resumedBatchCount": len(timings),
            "resumedBatchItems": summary(counts),
            "resumedBatchBytes": summary(sizes),
            "resumedBatchMs": summary(timings),
            "prepareThreeInputPlansMs": parse_ms,
            "newProcessReserveAndThreeBatchesMs": initial_ms,
            "rebuildPlanSealAndResumeMs": resume_ms,
            "certifyEveryStagedItemMs": certify_ms,
            "activateMetadataMs": commit_ms,
            "obsoleteItemsPurged": removed,
            "purgeMs": collect_ms,
            "unrelatedDocumentAndItemDigestsEqual": True,
            "oldPacketIdenticalBeforeAndAfterArtifactCertification": True,
            "retiredHandleRejected": True,
            "idempotentRetryAcknowledged": True,
            "freshStdio": stdio,
            "modelCalls": 0,
            "azureRequests": 0,
            "method": "A separate writer process exited cleanly after three batches. A new publisher resumed its "
            "durable cursor. One SQLite database emulates multiple record types. The MCP timer starts before process "
            "creation and includes initialized notification, tool listing, tool call, JSON parsing and equality of "
            "both text/structured views. OS file cache was warm. Staging uses one full ZIP edition and a master "
            "workbook. The fresh MCP and fresh CLI comparison uses a separate complete five-source library and "
            "the same FY2026 ZIP 00501 lookup as the baseline. CLI timings include process exit. No hosted "
            "consistency or billing was measured.",
        }
    finally:
        store.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("library", "originals", "output"):
        p.add_argument("--" + flag, type=Path, required=True)
    p.add_argument("--processes", type=int, default=15)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as d:
        result = run(Path(d), args.library, args.originals, args.processes)
    files = [
        *sorted((REPO / "src/fli_demo").glob("native_key_*.py")),
        Path(__file__).resolve(),
        Path(__file__).with_name("benchmark_native_key_store.py"),
        REPO / "demo/section_discovery/evaluation/mcp_client.py",
    ]
    result["implementationSHA256"] = {f.name: sha(f.read_bytes()) for f in files}
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["freshStdio"])
