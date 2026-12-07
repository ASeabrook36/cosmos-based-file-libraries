"""Apply the frozen evaluator to either panel, verifying whole original lines behind short answer-key quotes."""

import argparse
import json
import tempfile
from contextlib import contextmanager
from pathlib import Path

from demo.inline_reference import evaluate
from demo.structure_visibility.score_trial import load


def paths(transfer):
    name = "inline-reference-transfer" if transfer else "inline-reference"
    directory = evaluate.ROOT / "records"
    return {
        "fixture": evaluate.HERE / ("transfer" if transfer else "fixture"),
        "trial": directory / f"local-{name}-trials-20261204.json",
        "score": directory / f"local-{name}-scores-20261204.json",
        "answers": directory / f"local-{name}-answer-review-20261204.json",
        "work": Path(f"/private/tmp/fli-{name}-20261204"),
    }


@contextmanager
def source_coordinates(fixture):
    gold = load(fixture / "evaluation/gold.json")
    originals = {p.name: p.read_text().splitlines() for p in (fixture / "corpus").glob("*.md")}
    abbreviated = set()
    for question in gold:
        for fact in question["claims"]:
            for alternative in fact["alternatives"]:
                for span in alternative:
                    name, start, end = span["document"], span["start_line"], span["end_line"]
                    lines = originals[name]
                    assert 1 <= start <= end <= len(lines)
                    text = "\n".join(lines[start - 1 : end])
                    if text != span["quote"]:
                        assert start == end and span["quote"] and span["quote"] in text, span
                        abbreviated.add((name, start, end))
                        span["quote"] = text
    if not abbreviated:
        yield fixture
        return
    with tempfile.TemporaryDirectory() as directory:
        view = Path(directory)
        (view / "corpus").symlink_to((fixture / "corpus").resolve(), target_is_directory=True)
        (view / "evaluation").mkdir()
        (view / "evaluation/gold.json").write_text(json.dumps(gold, ensure_ascii=False))
        yield view


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("score", "answers"))
    cli.add_argument("--transfer", action="store_true")
    cli.add_argument("--write", action="store_true", help="Write the deterministic source score")
    cli.add_argument("--run", action="store_true", help="Launch blinded answer reviews on included Codex quota")
    cli.add_argument("--raw", action="store_true", help="Verify the blind reviewers' original model event files")
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    opts = cli.parse_args()
    panel = paths(opts.transfer)
    record = load(panel["trial"])
    # The sealed evaluator uses module-level paths. Configure them only in this single-panel CLI process.
    if opts.stage == "score":
        with source_coordinates(panel["fixture"]) as fixture:
            evaluate.FIXTURE = fixture
            result = evaluate.score(record)
        target, write = panel["score"], opts.write
        print(result["arms"], result["pairedOutcomes"])
    else:
        evaluate.FIXTURE = panel["fixture"]
        evaluate.GRADES = panel["answers"]
        evaluate.WORK = panel["work"]
        result = evaluate.review(record, opts.run, opts.workers, opts.raw)
        target, write = panel["answers"], opts.run
        print({a: sum(r["pass"] for r in result["rows"] if r["arm"] == a) for a in evaluate.ARMS})
    if write:
        from demo.structure_visibility.run_trial import qc

        qc.save(target, result)
    else:
        assert load(target) == result


if __name__ == "__main__":
    main()
