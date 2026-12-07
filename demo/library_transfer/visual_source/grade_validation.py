"""Resolve logically impossible visual grades while retaining the complete original vote."""

import sys
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.visual_source import trial

CATEGORIES = ("incorrect", "correct_insufficient_citation", "correct_fully_supported")
SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "reason": {"type": "string"},
    },
    "required": ["category", "reason"],
    "additionalProperties": False,
}
INSTRUCTION = (
    "\nIndependently choose exactly one of the three categories. The final category requires both "
    "a correct answer and a sufficient citation. Apply the same substantive grading rules above."
)


def main():
    if sys.argv[1] not in ("grade", "verify-grades"):
        raise ValueError("This correction only applies to visual grading")
    native_session = study.native.session

    def validated(path, prompt, schema, model, live):
        receipt = native_session(path, prompt, schema, model, live)
        original = receipt["decision"]
        if not original["supported"] or original["correct"]:
            return receipt
        repair = native_session("validated-" + path, prompt + INSTRUCTION, SCHEMA, model, live)
        decision = repair["decision"]
        effective = dict(
            correct=decision["category"] != "incorrect",
            supported=decision["category"] == "correct_fully_supported",
            reason=decision["reason"],
        )
        study.write_once(
            study.native.OUT / "validation" / (path.split("/")[-1] + ".json"),
            dict(originalThread=receipt["thread"], replacementThread=repair["thread"], decision=effective),
        )
        return {**receipt, "decision": effective}

    with patch.object(study.native, "session", validated):
        trial.main()


if __name__ == "__main__":
    main()
