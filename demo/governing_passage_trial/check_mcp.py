"""Exercise the two stdio tools and validate their wire output against the frozen answer inputs."""

import argparse
import hashlib
import json
import random
import select
import subprocess
import sys
import time
from contextlib import ExitStack

from audit import ARMS, FIXTURE, HERE, OUT, read


def request(pipe, message):
    pipe.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
    pipe.stdin.flush()
    if "id" not in message:
        return None
    if not select.select([pipe.stdout], [], [], 30)[0]:
        raise TimeoutError(message["method"])
    reply = json.loads(pipe.stdout.readline())
    assert reply["id"] == message["id"] and "error" not in reply, reply
    return reply["result"]


def measure(packets, *, v2=False):
    rows = {arm: [] for arm in ARMS}
    calls = []
    rng = random.Random(12062026)
    with ExitStack() as stack:
        processes = {}
        for arm in ARMS:
            command = [
                sys.executable,
                "-m",
                "demo.governing_passage_trial.reader_v2" if v2 else "fli_demo.governing_passages",
                "--corpus",
                str((HERE / "holdout_v2" if v2 else FIXTURE) / "corpus"),
                "--arm",
                arm,
            ]
            proc = stack.enter_context(subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE))
            stack.callback(proc.stdin.close)
            processes[arm] = proc
            request(
                proc,
                dict(
                    id=1,
                    method="initialize",
                    params=dict(
                        protocolVersion="2025-06-18",
                        capabilities={},
                        clientInfo={"name": "reader-replay", "version": "1"},
                    ),
                ),
            )
            request(proc, dict(method="notifications/initialized", params={}))
            listing = request(proc, dict(id=2, method="tools/list", params={}))
            assert [t["name"] for t in listing["tools"]] == ["search_passages"]
        rid = 3
        for repetition in range(5):
            shuffled = packets.copy()
            rng.shuffle(shuffled)
            for i, packet in enumerate(shuffled):
                for arm in ARMS[:: 1 if (i + repetition) % 2 else -1]:
                    started = time.perf_counter_ns()
                    result = request(
                        processes[arm],
                        dict(
                            id=rid,
                            method="tools/call",
                            params=dict(name="search_passages", arguments={"query": packet["question"]}),
                        ),
                    )
                    ms = (time.perf_counter_ns() - started) / 1e6
                    rid += 1
                    assert not result.get("isError") and len(result["content"]) == 1
                    data = json.loads(result["content"][0]["text"])
                    assert data == result["structuredContent"] and data["text"] == packet[arm]["text"]
                    rows[arm].append(ms)
                    if repetition == 0:
                        calls.append([packet["id"], arm, hashlib.sha256(data["text"].encode()).hexdigest()])
    return {"payloads": sorted(calls), "repeats": 5, "elapsedMs": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--v2", action="store_true")
    opts = parser.parse_args()
    out = OUT / "transfer-v2" if opts.v2 else OUT
    result = measure(read(out / "packets.json"), v2=opts.v2)
    dest = out / "wire-check.json"
    if opts.verify:
        assert result["payloads"] == read(dest)["payloads"]
    else:
        dest.write_text(json.dumps(result, indent=2) + "\n")
    from statistics import median

    print(len(result["payloads"]), "distinct source payloads", {k: median(v) for k, v in result["elapsedMs"].items()})
