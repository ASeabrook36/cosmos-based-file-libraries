"""Author and independently review an edition-sensitive test before running a retrieval engine."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parents[1] / "section_discovery/evaluation"))
from quota_cli import check_login, completion, field_schema, load, rate_limits, save  # noqa: E402

PARTS = {
    "officials": ("1", "2"),
    "equipment": ("3", "4", "5", "7"),
    "rounds": ("9", "10", "11", "12"),
    "attempts": ("A", "B", "C", "E", "F", "H"),
}
TYPES = ("revision", "scope_exception", "cross_document", "routine", "missing_answer")
STR = {"type": "string"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}


def arr(x):
    return {"type": "array", "items": x}


REF = field_schema({"file": STR, "start": INT, "end": INT})
CLAIM = field_schema({"fact": STR, "abstention": BOOL, "evidence": arr(REF)})
CASE = field_schema({"category": {"type": "string", "enum": list(TYPES)}, "question": STR, "claims": arr(CLAIM)})
AUTHOR = field_schema({"cases": arr(CASE)})
REVIEW = field_schema(
    {
        "reviews": arr(
            field_schema(
                {
                    "id": STR,
                    "verdict": {"type": "string", "enum": ["accept", "repair", "reject"]},
                    "note": STR,
                    "case": CASE,
                }
            )
        )
    }
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources(data):
    index = load(BASE / "sources.json")
    corpus = {}
    for entry in index:
        file = data / "corpus" / entry["name"]
        raw = file.read_bytes()
        assert digest(raw) == entry["sha256"] and len(raw) == entry["bytes"]
        corpus[entry["name"]] = raw.decode().splitlines()
    return corpus


def line_map(corpus, articles=None):
    # Compress repeated editions losslessly: each distinct original line carries all its file:line addresses.
    grouped = defaultdict(list)
    for name, original in corpus.items():
        article = None
        for i, line in enumerate(original, 1):
            m = re.match(r"^## .*Article ([0-9A-Z]+):", line)
            if m:
                article = m[1]
            if articles and article is not None and article not in articles:
                continue
            if line.strip():
                grouped[line].append(f"{name}:L{i}")
    return "\n".join(" ".join(refs) + " | " + s for s, refs in grouped.items())


def run_call(prompt, schema, work, label):
    g = rate_limits()
    if any(g.get(w) and g[w]["usedPercent"] >= 80 for w in ("primary", "secondary")):
        raise RuntimeError("At or above the prespecified 80% quota guard")
    save(work / label / "quota.json", g)
    return completion(prompt, schema, work / label, work / "neutral")


AUTHOR_PROMPT = (
    "You are a question writer for a frozen comprehension test on the WCA English Regulations and "
    "Guidelines. You have never seen a search engine, its behavior or any answer. Use exclusively the "
    "supplied source text. Each source line is shown once, preceded by ALL opaque filename and "
    "original line addresses where it occurs. A title and edition stamp identify each book. Line 3 is "
    "a version date, not proof of the date an unmentioned rule went into force.\n"
    "Write EXACTLY six distinct, realistic questions in your assigned subject group in this order: "
    "two 'revision' cases involving truly different official editions with a different practical "
    "decision, one 'scope_exception' with a competing general rule and exception, one "
    "'cross_document' requiring a regulation AND a guideline working together, one 'routine' ordinary "
    "direct answer, one 'missing_answer' demanding an exact local or event decision absent from all "
    "supplied rulebooks. For a revision question ask for both historical outcomes or make the edition "
    "essential to resolving an active distraction. Pin the inquiry to named editions, avoiding "
    "unsupported chronological assumptions. For other questions mention an edition where precision "
    "requires it. Use a variety of topics, and ask like a human. Avoid clause numbers, opaque "
    "filenames, internal labels, trivia on typesetting and overly leading questions. Choose clearer "
    "cases over fabricating a difference: if the assigned topic has fewer than two clear changed "
    "outcomes, make the second a substantive changed requirement or explicit policy limit without "
    "relying on silence about older editions. Keep expected answers narrow.\n"
    "For each question supply 1–3 independently necessary factual claims as concise, original "
    "paraphrases. Give each positive claim ALL decisive minimal SHA-bound file and 1-based line "
    "ranges (generally 1–3 lines each, max 6 per range), from the correct version. For an "
    "edition-specific claim include its original version line *when an edition distinction is "
    "necessary*, plus the substantive original lines, allowing equivalent fully supported evidence. "
    "Do not require extraneous facts. For a missing answer describe precisely what cannot be "
    "determined, abstention=true, evidence=[] and no invented rule, numerical amount or local "
    "decision. Explicitly separate what the published books specify versus what needs an event's "
    "unpublished information. For other claims abstention=false and nonempty evidence. Recheck your "
    "line numbers, exact supported decisions, underlying exceptions and the matching publication. "
    "Only return the structured output.\n"
)


REVIEW_PROMPT = (
    "Independently verify the proposed questions and answer keys using the FULL library of WCA "
    "regulations and guidelines supplied below. You have never seen retrieval, model answers, scores, "
    "previous author reasoning, implementation or grades. Lines are shown once with ALL original "
    "filenames and numbers each occurrence has. All books state their edition on original line 3. "
    "Check every MUST vs SHOULD, discretionary decision, exception, historical contrast, edition "
    "eligibility and whether the proposed citations suffice. For each proposed case use 'accept' only "
    "if the existing wording, claims and cited original ranges already support the decision exactly; "
    "return the same case. When a small change in question, fact or citations makes it unambiguous, "
    "use 'repair' and return the corrected full case. Use 'reject' for a genuinely invalid or "
    "outside-library case with no reasonable repair; never drop a case for anticipated difficulty. A "
    "missing answer must have no answer anywhere in the full supplied library. Confirm substantive "
    "two-edition contrasts exist; the absence of an older statement alone does not imply the opposite "
    "rule. All expected facts are concise paraphrases, never long quotes. Provide a short written "
    "verification of each ID. No assumptions about effective dates beyond explicit version wording. "
    "No search, outside information, retrieval results or policy suggestions.\n"
)


def assigned(work, data, phase):
    corpus = sources(data)
    if phase == "author":

        def job(item):
            name, articles = item
            prompt = (
                AUTHOR_PROMPT
                + "\nSubject group: "
                + name
                + "; articles "
                + ", ".join(articles)
                + ".\n\n"
                + line_map(corpus, articles)
            )
            return run_call(prompt, AUTHOR, work, "authors/" + name)[0]

        with ThreadPoolExecutor(max_workers=4) as ex:
            list(ex.map(job, PARTS.items()))
        return
    full = line_map(corpus)

    def review_item(item):
        n, name = item
        raw = load(work / "authors" / name / load(work / "authors" / name / "receipt.json")["output"])["cases"]
        if len(raw) != 6:
            raise ValueError(f"{name}: expected six proposed cases")
        proposed = [{"id": f"W{n * 6 + i:02d}", "case": row} for i, row in enumerate(raw, 1)]
        if phase == "certify":
            folder = work / "reviews" / name
            reviews = load(folder / load(folder / "receipt.json")["output"])["reviews"]
            proposed = [{"id": row["id"], "case": row["case"]} for row in reviews if row["verdict"] == "repair"]
            if not proposed:
                return {}
        prompt = (
            REVIEW_PROMPT
            + "\nPROPOSED CASES\n"
            + json.dumps(proposed, ensure_ascii=False)
            + "\n\nFULL LIBRARY\n"
            + full
        )
        return run_call(prompt, REVIEW, work, ("certification/" if phase == "certify" else "reviews/") + name)[0]

    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(review_item, enumerate(PARTS)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=["author", "review", "certify"], required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--dataset", type=Path, required=True)
    a = p.parse_args()
    check_login()
    assigned(a.work, a.dataset, a.phase)


if __name__ == "__main__":
    main()
