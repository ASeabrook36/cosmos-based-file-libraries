"""Build and check an independently authored edition-field extraction fixture packet."""

import argparse
import hashlib
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parents[1] / "section_discovery/evaluation"))
from quota_cli import check_login, completion, encode, field_schema, load, save  # noqa: E402
from run_source_context import ContextPilot  # noqa: E402

TYPE = {"type": "string"}
INTEGER = {"type": "integer"}
CASE = field_schema({"kind": TYPE, "document": TYPE, "expectedLine": INTEGER, "expectedValue": TYPE})
SCHEMA = field_schema({"cases": {"type": "array", "items": CASE}})
PROMPT = (
    "Independently design 24 short, original source-document test fixtures for an extractor that may attach an "
    "explicit publisher edition field from the front of a document. You know only this written requirement and "
    "have no access to a project or existing tests. Create 12 positive and 12 negative controls. Use completely "
    "fictional civilian document titles and no source excerpts. Positive variants should restate the same few "
    "publication labels equivalently in these representations: a standalone Version/Edition/Revision label under "
    "the sole ATX H1, a complete XML-style edition/version field, an opening-only edition/version element which "
    "repeats an explicit matching plain-text label, an HTML <meta name='version' content='...'> field, top-level "
    "scalar version/edition/revision in a first-line delimited YAML or TOML front matter block. Include quoted "
    "values, reordered neighboring metadata and a non-ASCII edition. Each positive document has exactly one "
    "applicable field and should be unambiguous. For negative controls use unrelated field names, a plain date "
    "of publication, fields scoped to a nested example or fenced code, body fields after a substantive paragraph, "
    "more than one contradictory version, incomplete markup or incomplete front matter, missing/empty values, "
    "fields inside comments or scripts, and a misleading superficially similar name. Do not mix two independent "
    "failures in one control. Each file needs some realistic body text. ExpectedLine is the exact 1-based field "
    "line for a positive or zero for no declared global edition. ExpectedValue is the exact meaning of the "
    "original label (without surrounding quotes, tag, key name or whitespace), else empty. Manually verify line "
    "numbers including blank lines. Supply a short descriptive kind. Return 24 cases. No advice, outside facts, "
    "project lookup or model-visible answer to any retrieval question."
)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["author", "check"])
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--quota-state", type=Path)
    args = p.parse_args()
    if args.phase == "author":
        check_login()
        guard = object.__new__(ContextPilot)
        guard.until = datetime(2026, 12, 3, 23, 0, tzinfo=UTC)
        guard.quota_state = args.quota_state
        guard.work = args.work
        guard.guard(force=True)
        reply, r = completion(PROMPT, SCHEMA, args.work / "author", args.work / "neutral")
        assert len(reply["cases"]) == 24
        rows = list(reply["cases"])
        random.Random(149731).shuffle(rows)
        save(args.work / "shuffled.json", rows)
        save(
            args.work / "author-receipt.json",
            {**r, "shuffledSHA256": hashlib.sha256(encode(rows).encode()).hexdigest()},
        )
        return
    from fli_demo.publisher_metadata import declared_edition

    rows = load(args.work / "shuffled.json")
    outcomes = []
    for i, row in enumerate(rows):
        result = declared_edition(tuple(row["document"].splitlines(keepends=True)))
        observed = (result.line, result.value) if result else (0, "")
        expected = (row["expectedLine"], row["expectedValue"])
        outcomes.append(
            {
                "fixture": i,
                "kind": row["kind"],
                "expected": expected,
                "observed": observed,
                "matched": expected == observed,
            }
        )
    save(args.work / "results.json", outcomes)
    print(sum(x["matched"] for x in outcomes), "/", len(outcomes))


if __name__ == "__main__":
    main()
