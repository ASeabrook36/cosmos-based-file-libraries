"""Count complete original utterance tokens from content-local offsets and preserve the frozen source trials."""

import bisect
from pathlib import Path
from statistics import mean
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.reader.engine import TOK

from . import score
from .fetch import OUT

DEST = OUT / "verified-content-tokens"


def local_tokens(src, proof):
    turns = []
    for lo, hi in proof["content"]:
        text = src.text[lo:hi]
        ids = TOK.encode_ordinary(text)
        if not ids:
            turns.append([])
            continue
        decoded, starts = TOK.decode_with_offsets(ids)
        assert decoded == text
        unique = sorted(set(starts) | {len(text)})
        ends = {a: b for a, b in zip(unique, unique[1:], strict=False)}
        turns.append([(lo + s, lo + ends[s]) for s in starts])
    intervals = sorted({tuple(v) for v in proof["intervals"]})

    def positions(pieces):
        return ([a for a, _ in pieces], [b for _, b in pieces])

    groups = [positions([x for turn in turns[a : b + 1] for x in turn]) for a, b in intervals]
    global_span = positions([x for i, turn in enumerate(turns) if any(a <= i <= b for a, b in intervals) for x in turn])
    return [g for g in groups if g[0]], global_span


def coverage(keys, shown):
    groups, combined = keys
    if not groups:
        return dict(discussionIntervals=None, discussionAll=None, discussionText=None)

    def count(chars):
        starts, ends = chars
        return sum(max(0, bisect.bisect_right(ends, b) - bisect.bisect_left(starts, a)) for a, b in shown)

    flags = [count(g) >= min(40, len(g[0])) for g in groups]
    return dict(
        discussionIntervals=mean(flags),
        discussionAll=int(all(flags)),
        discussionText=count(combined) / len(combined[0]),
    )


def freeze():
    study.write_once(
        DEST / "amendment.json",
        dict(
            status="Before any retrieval outcome was scored or inspected. The original evaluator and all indexes stay frozen.",
            issue="A content-only regression test found that a one-word turn could lose its entire token because a full-file "
            "subword began in the speaker delimiter. The original method also approximately counted a partial last token. "
            "This version retokenizes each original speaker content independently and counts a token only when all "
            "of its original characters are visible. The source questions, groups, budgets, ranges and thresholds are identical.",
            sourcePlan=study.filehash(OUT / "search-design.json"),
            implementation=study.filehash(Path(__file__)),
            regression=study.filehash(Path(__file__).with_name("test_reader.py")),
        ),
    )


def main():
    freeze()
    with patch.object(score, "transcript_tokens", local_tokens), patch.object(score, "score_meeting", coverage):
        docs, rows = score.replay()
    metrics, pairs = score.summaries(rows)
    study.write_once(DEST / "outcomes.json", dict(documents=docs, metrics=metrics, comparisons=pairs, rows=rows))
    original = study.read(OUT / "outcomes.json")
    for fam in ("squad", "qasper"):
        assert all(original["metrics"][k] == v for k, v in metrics.items() if k.startswith(fam + "/"))
    txt = [
        "# Held-out original paragraph and speaker-turn test",
        "The study used 88 previously unused original files and 306 human questions. Article answer spans, "
        "research paper highlights and meeting discussion coverage are three distinct measures of source recall. "
        "All readers use identical source citations, document scope and budgets. The source-token regression "
        "was fixed in a separately sealed evaluator before any results were scored. Every source receipt is replayed.",
        table(
            ["Family", "Files", "Queries", "Primary-keyed", "Total source tokens", "Physical units"],
            [
                [
                    f,
                    len(g),
                    metrics[f + "/combined/paragraph/900"]["n"],
                    metrics[f + "/combined/paragraph/900"]["keyed"],
                    sum(v["sourceTokens"] for v in g),
                    sum(v["units"] for v in g),
                ]
                for f in score.PRIMARY
                for g in [[d for d in docs if d["family"] == f]]
            ],
        ),
    ]
    for f, primary in score.PRIMARY.items():
        txt.extend(
            [
                "## " + f,
                table(
                    [
                        "Reader",
                        "A at 900",
                        "B at 900",
                        "Primary at 160 / 450 / 900",
                        "Mean source tokens, 900",
                        "Median local ms, 900",
                    ],
                    [
                        [
                            arm,
                            *[metrics[f"{f}/{p}/{arm}/900"].get(primary) for p in "AB"],
                            " / ".join(str(metrics[f"{f}/combined/{arm}/{c}"].get(primary)) for c in score.search.CAPS),
                            m["meanTokens"],
                            m["medianMs"],
                        ]
                        for arm in score.search.ARMS
                        for m in [metrics[f"{f}/combined/{arm}/900"]]
                    ],
                ),
                table(
                    [
                        "Original paragraphs/turns compared with",
                        "Change, pp",
                        "Question gains / losses",
                        "95% source-cluster interval",
                    ],
                    [
                        [b, z["changePP"], f"{z['wins']} / {z['losses']}", z["pooled95PP"]]
                        for b in ("shifted", "uniform", "flat85", "flat190", "near190", "flat425", "near425")
                        for z in [pairs[f"{f}/combined/{b}/900/paragraph"]]
                    ],
                ),
            ]
        )
    txt += [
        "SQuAD checks for the published short answer at its source position. QASPER checks a complete human "
        "highlight set. QMSum measures how many human-marked discussion intervals receive forty original content "
        "tokens, or the complete interval if shorter, excluding speaker labels. Outcomes JSON also preserves "
        "SQuAD sentence and paragraph, QASPER paragraph, and QMSum discussion-text coverage.",
        "The test measures local retrieval. None of these results are final-answer accuracy. Each reader's "
        "evidence allowance includes original citation overhead. Measurements reflect cached local CPU model "
        "weights and concurrent independent corpus runs. Source files are selected benchmark populations.",
    ]
    (DEST / "readout.md").write_text("\n\n".join(txt) + "\n")
    print("Validated exact source content for", len(rows), "question files", flush=True)


if __name__ == "__main__":
    import sys

    freeze() if "--freeze" in sys.argv else main()
