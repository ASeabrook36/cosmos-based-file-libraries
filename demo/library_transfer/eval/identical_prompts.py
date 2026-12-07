"""Measure answer variability from independently executed identical prompts already in the sealed trials."""

import argparse
import itertools
import json
from collections import defaultdict
from statistics import mean

from . import study

PANELS = {
    "primary": ("primary", "compact-primary", "compact-primary-matched", "raw-primary"),
    "external-a": ("external-a", "compact-external-a", "compact-external-a-matched"),
    "unscoped": ("unscoped", "raw-unscoped", "append-unscoped"),
    "external-b-scoped": ("external-b-scoped", "raw-external-b-scoped"),
    "external-c-scoped": ("external-c-scoped", "append-external-c-scoped"),
}


def compare(available=False):
    groups = defaultdict(dict)
    stages = {}
    for panel, names in PANELS.items():
        for name in names:
            p = study.root_for(name)
            if available and not (p / "reviews.json").exists():
                continue
            _, views = study.verify_seal(p)
            answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(p / "answers.json")}
            rows = study.read(p / "reviews.json")["rows"]
            stages[name] = {
                "answersSHA256": study.filehash(p / "answers.json"),
                "reviewsSHA256": study.filehash(p / "reviews.json"),
            }
            for r in rows:
                t, q, a = r["tier"], r["id"], r["arm"]
                answer = answers[t, q, a]
                packet = views[q][a]
                full = study.native.prompt(views[q]["question"], packet["text"])
                digest = study.qc.digest(full.encode())
                assert digest == answer["promptSHA256"]
                evidence = sorted(
                    (s["document"], s["start_line"], s["end_line"], s.get("start_char"), s.get("end_char"), s["text"])
                    for s in packet["sources"]
                )
                source_digest = study.qc.digest(json.dumps(evidence, ensure_ascii=False).encode())
                key = panel, t, q, digest, source_digest
                item = {
                    "sourceSetSHA256": source_digest,
                    "thread": answer["thread"],
                    "answerHash": study.qc.digest(answer["answer"].encode()),
                    "supported": r["supported"],
                    "correct": r["correct"],
                    "caseId": r["caseId"],
                }
                seen = groups[key].get(answer["thread"])
                if seen is not None:
                    assert seen == item
                groups[key][answer["thread"]] = item
    observations = []
    for (panel, tier, qid, digest, _), v in sorted(groups.items()):
        if len(v) < 2:
            continue
        entries = list(v.values())
        assert len({r["sourceSetSHA256"] for r in entries}) == 1
        ps = list(itertools.combinations(entries, 2))
        observations.append(
            {
                "panel": panel,
                "tier": tier,
                "id": qid,
                "promptSHA256": digest,
                "independentThreads": len(entries),
                "pairs": len(ps),
                "differentSupportPairs": sum(a["supported"] != b["supported"] for a, b in ps),
                "differentCorrectnessPairs": sum(a["correct"] != b["correct"] for a, b in ps),
                "identicalAnswerPairs": sum(a["answerHash"] == b["answerHash"] for a, b in ps),
                "identicalAnswersWithDifferentSupport": sum(
                    a["answerHash"] == b["answerHash"] and a["supported"] != b["supported"] for a, b in ps
                ),
                "entries": entries,
            }
        )

    def totals(rows):
        return {
            "replicatedPromptGroups": len(rows),
            "distinctQuestionPanelPairs": len({(r["panel"], r["id"]) for r in rows}),
            "independentThreads": sum(r["independentThreads"] for r in rows),
            "pairs": sum(r["pairs"] for r in rows),
            "differentSupportPairs": sum(r["differentSupportPairs"] for r in rows),
            "differentCorrectnessPairs": sum(r["differentCorrectnessPairs"] for r in rows),
            "promptsWithDifferentSupport": sum(r["differentSupportPairs"] > 0 for r in rows),
            "identicalAnswerPairs": sum(r["identicalAnswerPairs"] for r in rows),
            "identicalAnswersWithDifferentSupport": sum(r["identicalAnswersWithDifferentSupport"] for r in rows),
            "meanWithinPromptSupportDisagreementFraction": round(
                mean(r["differentSupportPairs"] / r["pairs"] for r in rows), 4
            )
            if rows
            else None,
        }

    return {
        "method": (
            "Post-hoc negative control from already completed trials. Match sealed question, model and exact complete "
            "native prompt bytes. Require identical source coordinates underlying the prompt. Count each distinct "
            "physical native thread once per group, even when a parent answer was reused under another name. "
            "Compare blind supported-answer grades on every unordered within-group pair. Give every distinct "
            "replicated prompt equal weight in the mean disagreement fraction. Replicated prompts are a selected "
            "subset, typically where several readers returned an identical evidence packet."
        ),
        "stages": stages,
        "total": totals(observations),
        "perTier": {t: totals([r for r in observations if r["tier"] == t]) for t in study.native.MODELS},
        "byPanel": {p: totals([r for r in observations if r["panel"] == p]) for p in PANELS},
        "observations": observations,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--available", action="store_true", help="Print an interim total without archiving a final result.")
    opts = p.parse_args()
    data = compare(opts.available)
    print(data["total"])
    if not opts.available:
        study.write_once(study.RECORDS / "identical-prompt-repeatability.json", data)
