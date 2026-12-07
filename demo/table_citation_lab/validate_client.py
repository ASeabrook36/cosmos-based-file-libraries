"""Replay all measured ordinary references through the public answer client and verify their original openings."""

from __future__ import annotations

import gzip
import json
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

import line_open_review
import trial

from demo.table_citation_lab.native import prepare
from fli_demo.file_library_import import build
from fli_demo.table_answer_client import TableAnswerClient


def replay():
    out = {}
    for series in ("prior", "fresh", "native", "line-transfer"):
        result = []
        if series == "line-transfer":
            root = trial.HERE / "autolink" / "fixture"
            base = trial.OUT / "line-transfer"
            traces = {
                tier: json.loads(gzip.decompress((base / tier / "traces.json.gz").read_bytes()))
                for tier in trial.MODELS
            }
            inputs = [(tier, r["id"], r["answer"], r["searches"]) for tier, rows in traces.items() for r in rows]
        elif series == "native":
            original = {(p["id"], p["arm"]): p for p in prepare.read(prepare.RECORD / "packets.json")}
            inputs = [
                (tier, r["id"], r["answer"], [original[r["id"], "current"]])
                for tier in trial.MODELS
                for r in prepare.read(prepare.RECORD / tier / "answers.json")
                if r["arm"] == "current"
            ]
        else:
            root = (trial.HERE if series == "fresh" else trial.previous.HERE) / "fixture"
            inputs = line_open_review.datasets(series)
        base = trial.OUT / "line-transfer" if series == "line-transfer" else trial.OUT / "line-open" / series
        old = {(r["tier"], r["id"]): r["openings"] for r in trial.read(base / "openings.json")}
        with ExitStack() as stack:
            if series == "native":
                parsed = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "index"
                build(prepare.HERE / "originals", parsed)
                client = stack.enter_context(
                    TableAnswerClient(parsed / "corpus", prepare.LIB, originals=prepare.HERE / "originals")
                )
                clients = {q["id"]: client for q in prepare.read(prepare.HERE / "questions.json")}
            else:
                clients = {}
                for file in root.glob("*/gold.json"):
                    client = stack.enter_context(TableAnswerClient(file.parent / "originals", file.parent.name))
                    clients.update({q["id"]: client for q in trial.read(file)})
            for tier, qid, answer, packets in inputs:
                client = clients[qid]
                client.delivered.clear()
                for packet in packets:
                    result_packet = client.search(packet.get("query") or packet["question"])
                    assert [trial.old.compact(s) for s in result_packet["sources"]] == packet["sources"]
                saved = client.bind(answer)
                opened = []
                for n, link in enumerate(saved["links"], 1):
                    actual = client.open(saved, n)
                    if link["format"] == "markdown":
                        headers = [actual["header"]["citation"]]
                    else:
                        headers = [s["citation"] for s in actual[0]["sources"][:-1]]
                    opened.append([link["reference"], headers])
                previous = (
                    [[o["reference"], o["headers"]] for o in old[tier, qid]]
                    if series == "native"
                    else [[ref, [header]] for ref, header in old[tier, qid]]
                )
                result.append(
                    dict(
                        tier=tier,
                        id=qid,
                        openings=len(opened),
                        same=previous == opened,
                        declined=[x for x in previous if x not in opened],
                        added=[x for x in opened if x not in previous],
                    )
                )
        out[series] = result
        print(
            series,
            len(result),
            "answers;",
            sum(r["openings"] for r in result),
            "openings;",
            [(r["tier"], r["id"], r["declined"], r["added"]) for r in result if not r["same"]],
        )
    target = trial.OUT / "public-client-replay.json"
    if "--verify" in sys.argv:
        assert trial.read(target) == out
    else:
        trial.save(target, out)


if __name__ == "__main__":
    replay()
