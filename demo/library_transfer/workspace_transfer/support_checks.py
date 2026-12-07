"""Report answer-side credibility checks alongside the original blind grades."""

import argparse
import time

from demo.library_transfer.eval import study

from . import judge_controls, offline, quote_answer_audit
from .build import OUT


def run(stage, wait):
    controls = judge_controls.OUT / stage
    quote = quote_answer_audit.ROOT / stage / "results.json"
    numeric = offline.OUT / stage / "evaluator/numeric-candidates/results.json"
    paths = [controls / "controls.json", controls / "observed.json", quote]
    if stage == "strict":
        paths.append(numeric)
    while not all(path.is_file() for path in paths):
        if not wait:
            return
        time.sleep(20)
    negative = study.read(paths[0])
    observed = study.read(paths[1])
    assert negative["observed"] == study.filehash(paths[1])
    lines = [
        "# How much confidence to place in the answer scores",
        "",
        "The original 7B judge received the proposed answer and only its cited evidence. In a separate check, "
        "the question, reference and cited excerpts stayed the same while the proposed answer was replaced. "
        "Each replacement below withholds the requested answer. A full-support grade is an error in that check.",
        "",
        "| Replacement | Fully supported grades | Completed grades | Cases |",
        "|---|---:|---:|---:|",
    ]
    for key, label in (("marker", "The single word “sufficient”"), ("abstain", "An explicit abstention")):
        stats = negative["results"].get(key, {})
        lines.append(
            f"| {label} | {stats.get('fullSource', 0)} | {stats.get('parsed', 0)} | {stats.get('tested', 0)} |"
        )
    lines += [
        "",
        "The two replacements use the same sampled cards. These counts test susceptibility to evidence leaking "
        "into the grade. They do not estimate the fraction of all trial answers judged incorrectly.",
        "",
        "| Comparison | Actual answers | Exact nonanswers | Nonanswers credited as fully supported |",
        "|---|---:|---:|---:|",
    ]
    for mode, v in observed.items():
        counts = v["counts"]["all"]
        lines.append(f"| {mode} | {counts['logical']} | {counts['exactNonanswer']} | {counts['nonanswerSupported']} |")
    lines += [
        "",
        "## Answering an exact quotation question",
        "",
        "For explicit single-blank questions naming a file, a mechanical check requires the answer to state "
        "the missing value or the completed statement, plus the completed quotation in a valid citation to "
        "that file. Other defensible phrasings may fall outside this check.",
        "",
        "| Treatment | Eligible answers | Judge credited | Exact answer and source confirmed |",
        "|---|---:|---:|---:|",
    ]
    for arm, v in study.read(quote)["groups"].items():
        lines.append(
            f"| {arm} | {v.get('eligible', 0)} | {v.get('judgeFull', 0)} | {v.get('independentlyConfirmed', 0)} |"
        )
    if stage == "strict":
        nums = study.read(numeric)
        assert nums["sourceJudgments"] == study.filehash(offline.OUT / stage / "evaluator/all-scored.json")
        lines += [
            "",
            "## Stating a computed number",
            "",
            "For each sampled question with a reproducible scalar operation, the audit compared all three "
            "answers with the value obtained independently from the original file. It ignores numbers occurring "
            "only in recognisable paths or source identifiers. A numerical match still requires the right scope, "
            "meaning and citations.",
            "",
            "| Returned evidence | Eligible | Asserted with a sole matching number | Multiple numbers including "
            "the value | Value absent | Judge credited while value absent |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for key, v in nums["summary"].items():
            if key.startswith("all/"):
                c = v["checks"]["sourceMention"]
                lines.append(
                    f"| {key[4:]} | {c['eligible']} | {c['soleAsserted']} | {c['amongMultiple']} | "
                    f"{c['absent']} | {c['judgeFullWhileAbsent']} |"
                )
        lines += [
            "",
            "[Candidate values and original-source receipts]"
            "(../workspace-offline/strict/evaluator/numeric-candidates/results.json)",
        ]
    base = "../" if stage == "strict" else "../../"
    lines += [
        "",
        f"[Every negative control]({base}workspace-judge-controls/{stage}/controls.json) · "
        f"[All quotation checks]({base}workspace-quote-answers/{stage}/results.json)",
        "",
    ]
    path = OUT / "answer-audit.md" if stage == "strict" else controls / "readout.md"
    tmp = path.with_suffix(".partial")
    tmp.write_text("\n".join(lines))
    tmp.replace(path)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["pilot", "strict"])
    cli.add_argument("--wait", action="store_true")
    args = cli.parse_args()
    run(args.stage, args.wait)
