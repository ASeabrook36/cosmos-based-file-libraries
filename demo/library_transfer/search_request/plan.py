"""Turn a user question into the first tool request without access to any indexed document."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

STR = {"type": "string"}
SCHEMA = {
    "type": "object",
    "properties": {
        "requests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"need": STR, "search": STR},
                "required": ["need", "search"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["requests"],
    "additionalProperties": False,
}
PROMPT = """You are about to search a private file library to answer the user's question. You haven't read any of its files.
Write the search request you would send. Use one slot when a single piece of evidence will suffice. Use two or three
only when they address distinct material facts needed for the answer. In each slot, give a short description of the
original evidence you need and a compact natural search query whose words might actually occur in the source.
Preserve names, dates, scope and comparisons from the question where applicable. Resolve redundancy across slots.
Do not answer, guess a missing fact, invent a name, or assert one of the possible multiple-choice answers."""


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--input", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--verify", action="store_true")
    a = c.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    qs = study.read(a.input)
    assert all(set(q) == {"id", "question"} for q in qs)
    study.write_once(
        out / "design.json",
        dict(
            questionsSHA256=study.filehash(a.input),
            implementation=study.filehash(Path(__file__)),
            protocol=study.filehash(Path(__file__).with_name("protocol.md")),
            model=study.native.MODELS["luna"],
        ),
    )

    def one(q):
        text = PROMPT + "\nUser question\n" + q["question"]
        rec = study.native.session("plan/" + q["id"], text, SCHEMA, study.native.MODELS["luna"], not a.verify)
        slots = []
        for v in rec["decision"]["requests"][:3]:
            v = {k: " ".join(v[k].split())[:360] for k in ("need", "search")}
            if v["need"] and v["search"] and v not in slots:
                slots.append(v)
        return dict(
            id=q["id"],
            question=q["question"],
            requests=slots,
            usage=rec["usage"],
            thread=rec["thread"],
            elapsedMs=sum(x["elapsedMs"] for x in rec["attempts"]),
        )

    with patch.multiple(
        study.native, OUT=out, WORK=Path("/private/tmp") / ("fli-library-transfer-" + out.name + "-20261206")
    ):
        if not a.verify:
            study.native.preflight()
        with ThreadPoolExecutor(2) as ex:
            rows = list(ex.map(one, qs))
    study.write_once(out / "requests.json", rows)


if __name__ == "__main__":
    main()
