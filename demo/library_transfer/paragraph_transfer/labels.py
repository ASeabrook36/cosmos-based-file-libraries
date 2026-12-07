"""Convert independent publisher annotations to original source proof sets, leaving unresolved cases visible."""

import bisect
import re

from demo.library_transfer.eval import study
from demo.library_transfer.paper_overviews.select import read
from demo.library_transfer.paper_replication import selection as papers

from . import select
from .fetch import CACHE


def source_keys(info):
    wiki = {r["title"]: r for r in study.read(select.SQUAD)["data"]}
    research = read("train")
    out = {}
    for f in info:
        if f["family"] == "squad":
            raw = wiki[f["upstream"].split("/", 1)[1]]
        elif f["family"] == "qasper":
            raw = research[f["upstream"].split("/", 1)[1]]
        else:
            raw = study.read(CACHE / f["upstream"])
        offsets = f["units"]
        src = (select.OUT / "corpus" / f["document"]).read_bytes().decode()
        for r in f["questions"]:
            kind = f["family"]
            m = {}
            if kind == "squad":
                i = r["sourceIndex"]
                p = raw["paragraphs"][i]
                q = next(z for z in p["qas"] if z["id"] == r["id"])
                assert r["question"] == q["question"] and src[slice(*offsets[i])] == p["context"]
                loc = offsets[i][0]
                ss = p["context"]
                starts = [0, *[j.end() for j in re.finditer(r"(?<=[.!?])\s+(?=\S)", ss)]]
                m = {"short": [], "sentence": [], "paragraph": [[[[offsets[i]]]]]}
                for a in q["answers"]:
                    x = a["answer_start"]
                    y = x + len(a["text"])
                    assert ss[x:y] == a["text"]
                    m["short"].append([[[[loc + x, loc + y]]]])
                    a_i = bisect.bisect_right(starts, x) - 1
                    b_i = bisect.bisect_right(starts, y - 1)
                    left = starts[a_i]
                    h = starts[b_i] if b_i < len(starts) else len(ss)
                    while h > left and ss[h - 1].isspace():
                        h -= 1
                    m["sentence"].append([[[[loc + left, loc + h]]]])
            elif kind == "qasper":
                q = next(z for z in raw["qas"] if z["question_id"] == r["id"])
                assert r["question"] == q["question"]
                lines, annotations, _ = papers.annotate(raw, q)
                assert src == "\n".join(lines)
                m = {"highlight": [], "paragraph": []}
                for a in annotations:
                    if not a.get("target"):
                        continue
                    if a["eligible"]["paragraphs"]:
                        m["paragraph"].append([[[offsets[i - 1]] for i in group] for group in a["paragraphGroups"]])
                    if a["eligible"]["highlights"]:
                        m["highlight"].append(
                            [
                                [
                                    [[offsets[n - 1][0] + i, offsets[n - 1][0] + j] for n, i, j in chain]
                                    for chain in alternatives
                                ]
                                for alternatives in a["chains"]
                            ]
                        )
            else:
                q = raw["specific_query_list"][r["sourceIndex"]]
                assert q["query"] == r["question"]
                spans = [[int(a), int(b)] for a, b in q["relevant_text_span"]]
                content = []
                for (lo, hi), turn in zip(offsets, raw["meeting_transcripts"], strict=True):
                    start = lo + len(turn["speaker"]) + 2
                    assert src[start:hi] == turn["content"]
                    content.append([start, hi])
                assert all(0 <= a <= b < len(content) for a, b in spans)
                m = dict(intervals=spans, content=content)
            out[f["document"], r["id"]] = m
    return out
