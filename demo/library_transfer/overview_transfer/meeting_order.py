"""Add the frozen source-order overview controls back to the original QMSum discovery sample."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.meeting.evaluate import bigrams, evidence_ranges
from demo.library_transfer.meeting.reader import WHOLE, Fragment
from demo.library_transfer.meeting.run import neutral
from demo.library_transfer.overview_transfer.trial import ORDER, Overview
from demo.library_transfer.reader.engine import slices, tokens, windows


def evaluate(data, out):
    root = study.RECORDS / "meetings"
    base = study.read(root / "outcomes.json")
    wanted = {z["id"]: z for z in base["rows"] if z["kind"] == "overview"}
    lock = study.read(root / "lock.json")
    results = []
    for f in lock["files"]:
        loc = f["path"]
        assert study.filehash(data / loc) == f["sha256"]
        item = study.read(data / loc)
        turns = item["meeting_transcripts"]
        queries = list(neutral(item, loc))
        original = item["general_query_list"] + item["specific_query_list"]
        chosen = [(k, q, r["answer"]) for (k, q), r in zip(queries, original, strict=True) if k in wanted]
        if not chosen:
            continue
        # Positional controls require only the same source fragments and 110-token groups.
        doc = Overview.__new__(Overview)
        doc.parts = [
            Fragment(i, a, b, t["content"][a:b], t["speaker"])
            for i, t in enumerate(turns)
            for a, b in slices(t["content"])
        ]
        doc.groups = {110: list(windows(list(range(len(doc.parts))), doc.parts, 110, 0))}
        topics = [r["relevant_text_span"] for r in item["topic_list"] if r["relevant_text_span"]]
        for k, q, answer in chosen:
            assert WHOLE.search(q)
            row = {
                "id": k,
                "document": loc,
                "arms": {
                    a: {
                        "topicCoverage": v["topicCoverage"],
                        "referenceBigramRecall": v["referenceBigramRecall"],
                        "tokens": v["tokens"],
                    }
                    for a, v in wanted[k]["arms"].items()
                },
            }
            for arm in ORDER:
                packet = doc.packet(q, None, None, arm)
                shown = defaultdict(int)
                grams = set()
                for i, a, b in packet["source"]:
                    text = turns[i]["content"][a:b]
                    shown[i] += tokens(text)
                    grams.update(bigrams(text))
                topic = [evidence_ranges(group, turns, shown) for group in topics]
                target = bigrams(answer)
                row["arms"][arm] = dict(
                    topicCoverage=mean(v["fractionIntervals"] > 0 for v in topic if v),
                    referenceBigramRecall=len(grams & target) / max(1, len(target)),
                    tokens=packet["tokens"],
                )
            results.append(row)
    assert len(results) == len(wanted)
    summary = {
        a: {m: mean(r["arms"][a][m] for r in results) for m in ("topicCoverage", "referenceBigramRecall", "tokens")}
        for a in results[0]["arms"]
    }
    study.write_once(
        out,
        dict(
            origin=study.filehash(root / "outcomes.json"),
            scope="Retrospective simple controls on the same original overview requests.",
            summary=summary,
            rows=results,
        ),
    )
    print(summary, flush=True)


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--data", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    evaluate(a.data, a.out)
