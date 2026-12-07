"""Source-side audit of the whole author abstract against each canonical synthesis answer."""

import hashlib
import json

from .freeze import save, sha
from .select import OUT

# The first two questions motivated this exploratory audit. Remaining abstracts were read against
# their original answer without looking at which original body paragraphs any reader returned.
REASONS = {
    "2a6469f8": "Personalization and self-play are named. Metric-specific training, per-user models, the two predictors and data filtering are missing.",
    "79a28839": "Explicitly proposes the phonetic-input LSTM language-identification model and reports improvement over acoustic neural models.",
    "352c081c": "No positive nonboolean canonical source target.",
    "4266aacb": "Reports neural methods outperforming some strong feature-based models and considers BERT. The size of the margin and an explicit improvement from contextualization are absent.",
    "97dac709": "States that demographic patterns were studied without the age and diagnosis findings in the target.",
    "2fea3c95": "Reports controlling gender and number, without the specific pronouns and associated verbs and adjectives.",
    "14c0328e": "The random baseline, numerical F1 values and size of the comparisons are missing.",
    "e0206772": "Describes the survey and taxonomy without the model by dataset comparisons or inception score results.",
    "5ea87432": "Introduces Polish embeddings without identifying the winning group, variant, or conclusion about unknown words.",
    "99d7bef0": "No positive nonboolean canonical source target.",
    "642c4704": "Mentions data scarcity and inconsistent decisions, without the full set of specific causes.",
    "2a859e80": "Calls for explicit criteria and states guidelines exist. It omits their individual rules.",
    "a85c2510": "Describes how cohesion is measured, without the group rankings or disagreement specified in the key.",
    "d5ff8fc4": "Describes the optimization objective without reporting its specific comparative divergence advantage.",
    "a9b10e3d": "No positive nonboolean canonical source target.",
    "28585841": "Does not give the future error correction or spoken language understanding plans.",
    "c8b9b962": "Reports that three limitations exist without identifying them.",
    "182b6d77": "Mentions publisher labels and limitations without the two annotated limitations.",
    "c82e945b": "Announces future features but does not identify the two specific features.",
    "114934e1": "Mentions evaluation on five datasets and generalization, without the consistent improvement over the baselines.",
    "f85f2a53": "Documents gender imbalance and performance disparities. The stated goal of creating fair systems is inferential.",
    "97d1ac71": "Describes document and sentence representations but omits sequence length changes and placement of special tokens.",
    "8d074aab": "Mentions limitations generally without identifying unknown or ambiguous words.",
    "58ee0cbf": "States that there is no large end-to-end dataset. It does not state that the generated poem can transfer poorly.",
    "b0d66760": "Describes the scoring method and dynamic balancing without presenting the three future research directions.",
}


def main():
    cohort = json.loads((OUT / "selection.json").read_text())["questions"]
    gold = {q["id"]: q for q in json.loads((OUT / "gold.json").read_text())}
    rows = []
    for q in cohort:
        short = q["id"][:8]
        if short not in REASONS:
            continue
        paper = (OUT / "corpus" / (q["paper"] + ".md")).read_text().splitlines()
        assert paper[1] == "## Abstract"
        st = "no target" if not gold[q["id"]]["target"] else ("sufficient" if short == "79a28839" else "insufficient")
        rows.append(
            dict(
                id=q["id"],
                paper=q["paper"],
                category=q["category"],
                judgment=st,
                reason=REASONS[short],
                originalAbstractLine=3,
                abstractSHA256=hashlib.sha256(paper[2].encode()).hexdigest(),
            )
        )
    assert len(rows) == 25
    save(
        OUT / "author-abstract-source-audit.json",
        dict(
            selectionSHA256=sha(OUT / "selection.json"),
            rows=rows,
            method="One analyst compared the full author-written abstract to all substantive details of the canonical "
            "positive target, including comparisons and scope. The two whole-paper contribution cases motivated "
            "the audit after initial inspection. The remaining 23 were audited from question, target and author "
            "abstract alone, without the corresponding retrieval packets. This is an exploratory sufficiency "
            "check for the named source and target, not a new benchmark grade or answer-model result.",
        ),
    )


if __name__ == "__main__":
    main()
