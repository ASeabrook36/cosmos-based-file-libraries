"""Verify a source-only review against all published primary packets and original documents."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "records" / "governing-passage-trial-20261206"
FIXTURE = HERE / "fixture"


def doc(reference):
    name, lo, hi = re.fullmatch(r"(.+):L(\d+)-L(\d+)", reference).groups()
    source = (FIXTURE / "corpus" / name).read_text().splitlines()
    assert 1 <= int(lo) <= int(hi) <= len(source)
    return name, "\n".join(source[int(lo) - 1 : int(hi)])


def read(path):
    return json.loads(path.read_bytes())


def spans(sources, citation):
    return [
        {"startChar": s["start_char"], "endChar": s["end_char"], "text": s["text"]}
        for s in sources
        if s["citation"] == citation
    ]


def verify(review, packets, questions):
    truth = {r["id"]: r for r in questions}
    expected = []
    for packet in packets:
        assert packet["question"] == truth[packet["id"]]["question"]
        for link in packet["relations"]:
            expected.append((packet["id"], link["seed"], link["target"]))
    rows = review["links"]
    assert sorted(expected) == sorted((r["id"], r["seed"], r["target"]) for r in rows)
    packet_by_id = {p["id"]: p for p in packets}
    counts = Counter()
    for row in rows:
        d, s = doc(row["seed"])
        _, t = doc(row["target"])
        packet = packet_by_id[row["id"]]
        (edge,) = (e for e in packet["relations"] if e["seed"] == row["seed"] and e["target"] == row["target"])
        lo, hi = edge["targetStartChar"], edge["targetEndChar"]
        assert row["targetStartChar"] == lo and row["targetEndChar"] == hi
        actual = spans(packet["governing"]["sources"], row["target"])
        assert {"startChar": lo, "endChar": hi, "text": row["targetText"]} in actual
        assert t[lo:hi] == row["targetText"]
        assert row["target"] + " | " + ("… " if lo else "") + row["targetText"] in packet["governing"]["text"]
        (seed,) = spans(packet["base"], row["seed"])
        assert row["seedStartChar"] == seed["startChar"] and row["seedEndChar"] == seed["endChar"]
        assert row["seedText"] == seed["text"] == s[seed["startChar"] : seed["endChar"]]
        nearby = spans(packet["nearby"]["sources"], row["target"])
        assert row["nearbySameLine"] == nearby
        for span in nearby:
            assert t[span["startChar"] : span["endChar"]] == span["text"]
            assert (
                row["target"] + " | " + ("… " if span["startChar"] else "") + span["text"] in packet["nearby"]["text"]
            )
        assert row["completeTargetInNearby"] == any(a["startChar"] <= lo and hi <= a["endChar"] for a in nearby)
        assert truth[row["id"]]["question"] == packet["question"]
        target_docs = {e["document"] for f in truth[row["id"]]["facts"] for e in f["evidence"]}
        assert (d not in target_docs) == row["seedWrongDocument"]
        assert row["governsSeed"] in ("yes", "no", "uncertain")
        assert row["bearingOnQuestion"] in ("material", "incidental", "misleading")
        counts[(row["governsSeed"], row["bearingOnQuestion"])] += 1
    assert len(review["questions"]) == len(packets)
    for r, p in zip(review["questions"], packets, strict=True):
        assert r["id"] == p["id"]
        target_docs = {e["document"] for f in truth[p["id"]]["facts"] for e in f["evidence"]}
        seed_docs = list(dict.fromkeys(x["document"] for x in p["base"]))
        assert r["offScopeSeedDocs"] == [d for d in seed_docs if d not in target_docs]
        assert r["observedBaseDocs"] == seed_docs
    for r in review["missExamples"]:
        for ref in r["relevantSource"]:
            doc(ref)
    assert review["packetsSHA256"] == hashlib.sha256((OUT / "packets.json").read_bytes()).hexdigest()
    return counts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true", help="Check the saved source-only review (default action).")
    cli.add_argument("--v2", action="store_true", help="Check the independent six-document transfer panel.")
    if cli.parse_args().v2:
        OUT = OUT / "transfer-v2"
        FIXTURE = HERE / "holdout_v2"
    print(verify(read(OUT / "link-review.json"), read(OUT / "packets.json"), read(FIXTURE / "gold.json")))
