"""Replay native time citations with a pinned-source compiler built on a different machine."""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

from fli_demo.tz_mcp import DEFAULT
from fli_demo.tz_receipts import ReceiptServer, resolve_answer

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
from quota_cli import digest, encode, load  # noqa: E402
from run_native_time_receipts import TEMPLATE, check_source_values, seal, stats  # noqa: E402


def historical_compiler_identity(packet, original_executable_hash):
    """With identical data and TZif, the new executable hash changes these two receipt fields only."""
    if packet.get("kind") != "computed_time":
        return packet
    receipt = {k: v for k, v in packet["receipt"].items() if k != "computationSHA256"}
    receipt["compilerSHA256"] = original_executable_hash
    calc = packet["calculation"]
    native = {**calc, "results": [{k: v for k, v in r.items() if k != "citeResult"} for r in calc["results"]]}
    receipt["computationSHA256"] = hashlib.sha256(
        json.dumps([native, receipt], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {**packet, "receipt": receipt}


def replay(path, study, zic):
    report = load(path)
    original = report["freeze"]["compilerSHA256"]
    a = SimpleNamespace(
        study=study,
        corpus=study / "corpus",
        gold=study / "evaluation/gold.json",
        questions=study / "evaluation/questions.json",
        zic=zic,
    )
    local = seal(a)
    assert {**local, "compilerSHA256": original} == report["freeze"]
    trials = report["trials"]
    assert report["byConfig"] == stats(trials)
    assert [[t["id"], t["config"], t["repeat"]] for t in trials] == local["jobs"]
    session_ids = [t["sessionSHA256"] for t in trials if t["sessionSHA256"]]
    assert len(session_ids) == len(set(session_ids))
    counts = {
        "nativePromptsAndRenderedAnswers": 0,
        "successfulToolPackets": 0,
        "rawByteIdentical": 0,
        "verifiedAfterTransposingExecutableIdentity": 0,
        "explicitCitationsReexpanded": 0,
    }
    for t in trials:
        assert digest((TEMPLATE + t["question"]).encode()) == t["promptSHA256"]
        server = ReceiptServer(study, t["config"] == "receipts", zic)
        delivered = []
        for action in t["tools"]:
            try:
                packet = server.call(action["tool"], action["arguments"])
            except (KeyError, ValueError) as exc:
                assert str(exc) == action["rejection"]
                continue
            assert "packetSHA256" in action
            check_source_values(packet["sources"], a.corpus)
            counts["successfulToolPackets"] += 1
            if digest(encode(packet).encode()) == action["packetSHA256"]:
                counts["rawByteIdentical"] += 1
            else:
                assert packet["receipt"]["compilerSHA256"] != original
                physical = historical_compiler_identity(packet, original)
                assert digest(encode(physical).encode()) == action["packetSHA256"], (
                    "Other source or compiler output changed"
                )
                counts["verifiedAfterTransposingExecutableIdentity"] += 1
            delivered.append(packet)
        text, used, issue = resolve_answer(t["rawAnswer"], delivered)
        assert text == t["answer"] and used == t["usedReceipts"] and (issue is None or issue == t["citationIssue"])
        counts["explicitCitationsReexpanded"] += len(used)
        counts["nativePromptsAndRenderedAnswers"] += 1
    return {**counts, "recordedCompilerSHA256": original, "replayCompilerSHA256": local["compilerSHA256"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, default=ROOT / "records/local-native-iana-result-receipts-20261203.json")
    p.add_argument("--study", type=Path, default=DEFAULT)
    p.add_argument("--zic", default="zic")
    a = p.parse_args()
    zic = shutil.which(a.zic)
    if not zic:
        p.error("A local zic is required")
    print(json.dumps(replay(a.record, a.study, zic), indent=2))
