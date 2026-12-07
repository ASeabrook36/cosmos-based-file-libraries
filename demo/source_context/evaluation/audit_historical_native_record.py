"""Independently verify public historical results against original native session, grading and source bytes."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def read(p):
    return json.loads(p.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canon(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def events(p):
    return [json.loads(s) for s in p.read_bytes().splitlines() if s.startswith(b"{")]


def audit(library, private, report, reproduced):
    assert report.read_bytes() == reproduced.read_bytes()
    record = read(report)
    source = {}
    for n, h in record["freeze"]["manifest"]["documents"].items():
        raw = (library / "corpus" / n).read_bytes()
        assert sha(raw) == h
        source[n] = raw.decode().splitlines(keepends=True)
    seen = set()
    count = Counter()

    def check_sessions(seq, usage):
        ids = [e["thread_id"] for e in seq if e["type"] == "thread.started"]
        assert len(ids) == 1 and ids[0] not in seen
        seen.add(ids[0])
        assert [e["usage"] for e in seq if e["type"] == "turn.completed"] == [usage]
        return ids[0]

    def check_original(row):
        doc, lo, hi = re.fullmatch(r"(.+):L(\d+)-L(\d+)", row["citation"]).groups()
        assert 0 < int(lo) <= int(hi) <= len(source[doc])
        assert row["text"] == "".join(source[doc][int(lo) - 1 : int(hi)])
        return doc, int(lo), int(hi)

    for r in record["trials"]:
        folder = private / "sessions" / r["model"] / r["config"] / r["id"]
        raw = folder / "events.jsonl"
        assert sha(raw.read_bytes()) == r["eventsSHA256"]
        assert sha((folder / "prompt.txt").read_bytes()) == r["promptSHA256"]
        ev = events(raw)
        assert sha(check_sessions(ev, r["usage"]).encode()) == r["sessionSHA256"]
        items = [z["item"] for z in ev if z["type"] == "item.completed"]
        assert [x["text"] for x in items if x["type"] == "agent_message"][-1] == r["answer"]
        native = [x for x in items if x["type"] == "mcp_tool_call"]
        for x, action in zip(native, r["calls"], strict=True):
            assert (
                x["server"] == "section_library"
                and x["tool"] == action["tool"]
                and x["arguments"] == action["arguments"]
            )
            if "packetSHA256" not in action:
                assert x["status"] != "completed" or x["result"].get("is_error") or x["result"].get("isError")
                count["rejectedCalls"] += 1
                continue
            result = x["result"]
            packet = json.loads(result["content"][0]["text"])
            assert packet == (result.get("structured_content") or result.get("structuredContent"))
            assert sha(canon(packet)) == action["packetSHA256"]
            for row in packet["sources"]:
                doc, lo, hi = check_original(row)
                assert (doc, lo, hi) == (row["document"], row["start_line"], row["end_line"])
                assert row["source_sha256"] == record["freeze"]["manifest"]["documents"][doc]
                count["nativeSourceExcerpts"] += 1
            count["nativePackets"] += 1
        checks = list((folder / "judges").rglob("receipt.json"))
        refs = r["review"]["receipts"]
        assert len(checks) == len(refs)
        for path in checks:
            j = read(path)
            at = path.parent
            assert sum(all(j[k] == v for k, v in a.items()) for a in refs) == 1
            prompt = (at / "input.txt").read_bytes()
            message = json.loads(prompt.splitlines()[-1])
            assert set(message) == {
                "question",
                "answer",
                "unanswerable",
                "claims",
                "deliveredSources",
                "verifiedContinuousCitations",
            }
            assert message["question"] == r["question"]
            for s in message["deliveredSources"] + message["verifiedContinuousCitations"]:
                check_original(s)
                count["blindJudgeSourceExcerpts"] += 1
            assert sha(prompt) == j["inputHash"] and sha(canon(read(at / "schema.json"))) == j["schemaHash"]
            assert sha((at / j["output"]).read_bytes()) == j["outputHash"]
            e = at / f"events-{j['attempt']}.jsonl"
            assert sha(e.read_bytes()) == j["eventsHash"] and j["provider"] == "ChatGPT-authenticated Codex"
            judge = events(e)
            check_sessions(judge, j["usage"])
            last = [
                v["item"]["text"]
                for v in judge
                if v["type"] == "item.completed" and v["item"]["type"] == "agent_message"
            ][-1]
            assert json.loads(last) == read(at / j["output"])
            count["judgeReceipts"] += 1
        count["nativeReaderSessions"] += 1
    assert count["nativePackets"] == record["verifiedOriginalPackets"]
    assert count["judgeReceipts"] == record["verifiedBlindJudgeReceipts"]["successfulCalls"]
    return {
        "scorecardSHA256": sha(report.read_bytes()),
        "independentlyRepublishedSHA256": sha(reproduced.read_bytes()),
        "sourceHashes": record["freeze"]["manifest"]["documents"],
        "verified": dict(count),
        "distinctNativeThreads": len(seen),
        "azureSpendUSD": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--scorecard", type=Path, default=ROOT / "records/local-native-historical-gsa-mcp-20261203.json")
    p.add_argument("--reproduced", type=Path, required=True)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    result = json.dumps(audit(a.library, a.private, a.scorecard, a.reproduced), indent=2) + "\n"
    if a.output:
        a.output.write_text(result)
    print(result)
