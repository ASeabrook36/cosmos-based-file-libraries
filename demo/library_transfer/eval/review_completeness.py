"""Preserve malformed vote batches and replace them with a complete, independently generated receipt."""

import argparse
import json
from contextlib import contextmanager
from unittest.mock import patch

from . import study


@contextmanager
def validate_batches(out):
    original = study.native.session

    def session(path, prompt, schema, model, live):
        first = original(path, prompt, schema, model, live)
        if not path.startswith("review/") or schema != study.common.SCHEMA:
            return first
        cases = json.loads(prompt[prompt.index("[{") :])
        expected = {c["caseId"]: len(c["facts"]) for c in cases}

        def valid(receipt):
            values = receipt["decision"]["cases"]
            return (
                sorted(r["caseId"] for r in values) == sorted(expected)
                and all(len(r["facts"]) == expected[r["caseId"]] for r in values)
                and all(f["correct"] or not f["supported"] for r in values for f in r["facts"])
            )

        if valid(first):
            return first
        for attempt in (1, 2):
            new_path = f"complete-review/{path.split('/')[-1]}-{attempt}"
            guide = "Return every supplied opaque case exactly once. Required case identifiers and fact counts: "
            second = original(new_path, guide + json.dumps(expected) + "\n" + prompt, schema, model, live)
            if valid(second):
                study.write_once(
                    out / "completed-reviews" / (path.split("/")[-1] + ".json"),
                    dict(
                        originalThread=first["thread"],
                        originalPath=path,
                        replacementThread=second["thread"],
                        replacementPath=new_path,
                        expected=expected,
                    ),
                )
                return second
        raise RuntimeError("No complete valid judgment after two independent replacement requests")

    with patch.object(study.native, "session", session):
        yield


def run(stage, workers):
    out = study.root_for(stage)
    with study.context(out, stage), validate_batches(out):
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers)
        study.grades(out, False, workers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    args = parser.parse_args()
    run(args.stage, args.workers)
