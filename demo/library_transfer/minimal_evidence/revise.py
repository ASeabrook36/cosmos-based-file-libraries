"""Repair only problems found by the source-only reviewer, using authorized original question lines."""

import json

from .prepare import FIXTURE, HERE


def revise():
    proposed = json.loads((HERE / "proposal.json").read_bytes())
    qs = {q["id"]: q for q in proposed}
    original = {q["id"]: q for q in json.loads((FIXTURE / "gold.json").read_bytes())}

    def span(qid, fi, doc, line, start, end):
        permitted = {
            s["start_line"]
            for f in original[qid]["facts"]
            for choice in [f["evidence"], *f.get("alternatives", [])]
            for s in choice
            if s["document"] == doc
        }
        if line not in permitted:
            raise ValueError("Line not originally authorized for question.")
        source = (FIXTURE / "corpus" / doc).read_text().splitlines()[line - 1]
        a = source.index(start)
        b = source.index(end, a + len(start)) + len(end) if end else a + len(start)
        return dict(document=doc, start_line=line, end_line=line, start_char=a, end_char=b, quote=source[a:b])

    # Connect previously implicit character referents in F03 and F06.
    q = "F02"
    qs[q]["facts"][0]["evidence"].append(span(q, 0, "persuasion.md", 45, "The Kellynch property", "in its possessor."))
    q = "F03"
    qs[q]["facts"][0]["evidence"].append(
        span(q, 0, "emma.md", 85, "a very good thing for Miss Taylor", "Mr. Weston were to marry her")
    )
    q = "F06"
    qs[q]["facts"][1]["evidence"].insert(0, span(q, 1, "persuasion.md", 77, "The undesirableness", "for Sir Walter"))
    qs[q]["facts"][0]["evidence"] = [
        span(q, 0, "emma.md", 111, "It was now some time since Miss Taylor", "and obtained his wife")
    ]
    # Each comparative requires the matching name and quantity already cited for the other fact in the same question.
    q = "I03"
    left, right = qs[q]["facts"]
    first = list(left["evidence"])
    second = list(right["evidence"])
    left["evidence"] = first + [s for s in second if s["start_line"] in (63, 73)]
    right["evidence"] = [s for s in first if s["start_line"] in (41, 53)] + second
    return proposed


if __name__ == "__main__":
    (HERE / "revision.json").write_text(json.dumps(revise(), indent=2, ensure_ascii=False) + "\n")
