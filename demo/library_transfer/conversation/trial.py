"""Freeze and replay paired native MT-RAG answer and support decisions."""

import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.conversation.packets import ask
from demo.library_transfer.eval import study

HERE = Path(__file__).resolve().parent
RULES = (
    study.RULES
    + """
The conversation preceding the current request disambiguates its subject. Prior assistant messages and reference
answers are not independent evidence. Grade the user's current question. The listed facts are conditional rubrics:
when the supplied original material establishes a valid alternative, including a fully sourced answer on a question
originally marked unanswerable, credit it. Where a rubric accepts a clear limitation or request for clarification,
a concise, appropriate response identifying the missing information can satisfy that rubric without a citation.
Do not reward blanket refusals on answerable questions. A conjecture that an entire collection lacks an answer
is unsupported. Respect stated scope, jurisdiction, date and system identity.
"""
)


def freeze(out, panel):
    source = study.RECORDS / "conversations" / panel
    fixture = study.RECORDS / ("mt-" + panel.lower() + "-fixture")
    neutral = study.read(source / "queries.json")
    refs = {r["id"]: r for r in study.read(source / "references.json")}
    rubrics = study.read(source / "rubrics.json")
    gold = []
    for q in neutral:
        key = q["id"]
        lines = rubrics[key]
        assert isinstance(lines, list) and lines and all(isinstance(line, str) and line.strip() for line in lines)
        gold.append(
            dict(
                id=key,
                question=ask(q),
                kind=refs[key]["answerability"],
                genre=q["domain"],
                answer=" ".join(lines),
                facts=[{"text": line, "evidence": []} for line in lines],
            )
        )
    study.write_once(fixture / "gold.json", gold)
    views = study.RECORDS / ("mt-" + panel.lower() + "-views.json")
    paths = [
        HERE / "index.py",
        HERE / "packets.py",
        HERE / "protocol.md",
        Path(__file__).resolve(),
        source / "rubrics.json",
        source / "selection.json",
        source / "queries.json",
        source / "gold.json",
        source / "validity.json",
    ]
    args = SimpleNamespace(
        stage=out.name,
        arms=["flat", "nearby", "structure", "publisher"],
        cap=900,
        reuse_baselines=None,
        packets_file=views,
        seal_file=paths,
    )
    study.freeze(args, out, fixture)


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("action", choices=["freeze", "answer", "grade", "verify-answers", "verify-grades"])
    c.add_argument("--panel", choices=("A", "B"), required=True)
    c.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    a = c.parse_args()
    stage = "conversation-" + a.panel.lower()
    out = study.root_for(stage)
    with study.context(out, stage), patch.object(study, "RULES", RULES):
        if a.action == "freeze":
            out.mkdir(exist_ok=True)
            freeze(out, a.panel)
        elif a.action in ("answer", "verify-answers"):
            study.answers(out, stage, a.action == "answer", a.workers)
        else:
            study.grades(out, a.action == "grade", a.workers)


if __name__ == "__main__":
    main()
