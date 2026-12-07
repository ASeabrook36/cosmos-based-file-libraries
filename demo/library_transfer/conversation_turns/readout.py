"""Publish the paired retrieval findings. Resample original scenes together within an episode."""

import gzip
import json
from collections import defaultdict

import numpy as np

from demo.library_transfer.eval import study

from .score import ARMS, ORDINARY
from .sources import OUT


def paired(rows, selected, scope, cap, cohort, remove):
    data = defaultdict(dict)
    for r in rows:
        if (r["scope"], r["cap"], r["cohort"], r["status"]) == (scope, cap, cohort, "aligned") and r[
            "id"
        ] not in remove:
            data[r["id"]][r["arm"]] = r["same"]
    clusters = defaultdict(lambda: defaultdict(list))
    for qid, values in data.items():
        rec = selected[qid]
        clusters[rec["panel"], rec["family"]][rec["group"]].append([values[a] for a in ARMS] + [1])
    totals = np.zeros((10000, len(ARMS) + 1))
    rng = np.random.default_rng(141209)
    for gs in clusters.values():
        v = np.array([np.sum(examples, axis=0) for examples in gs.values()])
        totals += v[rng.integers(0, len(v), size=(len(totals), len(v)))].sum(axis=1)
    difference = (totals[:, ARMS.index("speaker")] - totals[:, : len(ORDINARY)].max(axis=1)) / totals[:, -1]
    return [round(float(x), 2) for x in np.quantile(100 * difference, [0.025, 0.975])]


def run():
    rows = json.loads(gzip.decompress((OUT / "scores.json.gz").read_bytes()))
    selected = {r["id"]: r for r in study.read(OUT / "selection.json")["selected"]}
    groups = study.read(OUT / "results.json")["results"]
    removed = set(study.read(OUT / "independence.json")["excludedQuestionIDs"])
    lines = [
        "# Does recording who spoke help a search agent find attributable evidence?",
        "",
        "We searched 240 previously unused originals using 240 published questions. Each of two mixed libraries held "
        "24 business emails or threads, 24 work chats, 24 radio discussions, 24 court transcripts and 24 fictional "
        "dialogues. The ordinary reader already saw each original speaker name. The candidate also indexed which "
        "words belonged to that speaker. On a question explicitly asking what one identifiable speaker said or "
        "thought, it returned up to three excerpts from that person's original turns, then filled the remaining "
        "allowance from ordinary search. It used the same passage embeddings and made no model calls. "
        "[QAConv release](https://github.com/salesforce/QAConv) · "
        "[FriendsQA release](https://github.com/emorynlp/FriendsQA) · "
        "[Frozen test](../../../demo/library_transfer/conversation_turns/protocol.md)",
        "",
        "We drew 160 questions without requiring attribution language, one per source, and 80 additional questions "
        "with attribution wording. The scoring unit is an original answer span and its original speaker label in one "
        "citation block. The conversation collection supplies reference answers and a target segment. The fictional "
        "dialogue collection supplies exact labeled utterances. Eight ordinary and three additional questions were "
        "unanswerable. Two ordinary and four additional questions had no verified span under the literal scoring rule. "
        "The reader used all files and questions. The denominator below counts scorable answer locations. This metric "
        "measures what the agent could read. Fully supported model answers would require a separate trial.",
        "",
        "| File scope | Questions | Budget | Scorable | Passage | Near 190 | Near 425 | Whole if it fits | "
        "Large parent around hit | Speaker | Ignore identity | Shift identity |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for scope in ("library", "given"):
        for cohort in ("natural", "attribution"):
            for cap in (160, 900, 5000):
                d = groups[f"{scope}/{cap}/{cohort}"]["all"]
                lines.append(
                    "| "
                    + " | ".join(
                        map(str, [scope, cohort, cap, d["speaker"]["aligned"], *(d[arm]["sameBlock"] for arm in ARMS)])
                    )
                    + " |"
                )
    result = {}
    for scope in ("library", "given"):
        for cap in (160, 900, 5000):
            for cohort in ("natural", "attribution"):
                result[f"{scope}/{cap}/{cohort}"] = paired(rows, selected, scope, cap, cohort, removed)
    study.write_once(
        OUT / "paired-intervals.json",
        dict(
            metric="Candidate minus reselected best ordinary. Paired resample of original groups within each collection and panel.",
            excludes=sorted(removed),
            intervalsPP=result,
        ),
    )
    primary = result["library/900/natural"]
    lines += [
        "",
        "At 900 tokens across each whole library, ordinary short passages and the speaker reader both returned "
        "**112/150** attributable answers. The counts matched in each of the five families. The candidate changed the "
        "opening on 13 of the 160 ordinary questions. Returning the entire highest-ranked document when it fit "
        "scored 116/150. Removing two transcripts of the same court proceeding that shared 89% of their substantial "
        "turns gave 111/149 for both short passages and the candidate, and 115/149 for whole-if-it-fits. "
        f"The paired 95% interval versus the best ordinary reader was **{primary[0]} to {primary[1]} percentage "
        "points** after this exclusion. Two models were not called on this reader because it missed the predeclared "
        "natural-question threshold. [Original-source and overlap audit](source-audit.json) · "
        "[Overlap sensitivity](independence.json) · [Paired intervals](paired-intervals.json)",
        "",
        "At 160 tokens on the extra attribution questions, whole-library ordinary search scored 33/73, the speaker "
        "tool 38/73, and the same excerpt selection with speaker identity ignored 36/73. Giving the tool a different "
        "turn's speaker for *ranking only* reduced it to 28/73. Every displayed name still matched the original "
        "speaker. This shows the choice of person can matter at a tight limit, though the gain attributable "
        "specifically to the correct speaker over simply ranking short turns was two questions.",
        "",
        "With a 5,000-token allowance on ordinary whole-library questions, the large parent around the best passage "
        "kept the answer and speaker together on 133/150. Short passages reached 123/150. Short passages still "
        "returned the answer span somewhere more often, 143/150 versus 135/150. Returning a long contiguous excerpt "
        "can improve attribution while reducing the variety of relevant passages.",
        "",
        "The speaker index added 6,176,768 bytes of local full-text indexes and 313,480 compressed bytes of addresses "
        "across the two libraries, and took 1.23 seconds combined to build after passage indexing. Primary median "
        "local retrieval and rendering took 10.8 ms with speaker-aware excerpts and 9.7 ms for ordinary short "
        "passages. Both averaged 899.9 source tokens. The original budget-fitting routine occasionally retried "
        "many excerpts that could not fit in the last few tokens, reaching 5.9 seconds for the slowest primary "
        "search with either method. All figures are local, excluding ingestion from per-query time. "
        "[Full metrics and per-family breakdown](results.json) · [Per-question measurements](scores.json.gz)",
        "",
        "The tested releases supply speaker names and turn boundaries explicitly. Extracting reliable speakers from "
        "an arbitrary uploaded email, scan or script remains an independent ingestion question. The two collections "
        "and the equal family weighting also differ from the mix a customer might upload.",
    ]
    (OUT / "readout.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    run()
