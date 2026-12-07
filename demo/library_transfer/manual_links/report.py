"""Summarize original editorial reference recovery and its applicability to independent questions."""

from demo.library_transfer.eval import study as artifacts
from demo.library_transfer.eval.raw_report import table_row

from . import editorial_body, study

NAMES = {
    "flat": "190-token passages",
    "nearby": "190-token passages plus nearby lines",
    "raw425": "425-token passages",
    "raw425_neighbor": "425-token passages plus neighboring passage",
    "raw_multiscale": "Short and long passages",
    "seed_raw": "Same seed followed by remaining ordinary hits",
    "seed_near": "Same seed followed by nearby lines",
    "seed_links": "Same seed followed by explicit manual references",
}


def render():
    m = study.Manual(study.ROOT)
    study.score(m)
    editorial_body.run()
    result = artifacts.read(study.OUT / "comparison.json")
    design = artifacts.read(study.OUT / "design.json")
    _, official = study.cohort(m)
    assert result["digest"] == artifacts.filehash(study.OUT / "freeze.json")
    results = result["summary"]
    docs = design["corpus"]["files"]
    rev = design["corpus"]["commit"]
    n = results["all/seed_links"]["n"]
    linked = results["linked/seed_links"]["n"]
    redirects = results["redirect/seed_links"]["n"]
    body = [
        "# Which sources did Django’s editors direct readers to?",
        "",
        f"The entire manual contained {docs} original documents, {result['sourceWords']:,} words and "
        f"{result['parsedOriginalEdges']:,} resolvable cross-file references. We used all {n} standalone "
        "question headings in the FAQ. Every reader searched the complete manual under a ceiling of 900 tokens. "
        "The experimental reader began with 350 tokens of ordinary ranked passages and used up to two explicit "
        "references in that material to retrieve excerpts from the target sources. It returned one packet.",
        "",
        f"The original FAQ answer referred to another manual document on {linked}/{n} questions. "
        f"{redirects} were short answers directing the reader to one other source. A strict hit includes the "
        "original reference and at least one complete substantive introductory line from its own target. "
        "The factual necessity of each reference was outside the editorial study.",
        "",
        table_row(
            [
                "Reader",
                "Any strict target",
                "All strict targets",
                "Any strict target on short redirects",
                "Found FAQ source on all questions",
                "Mean source tokens",
                "Median retrieval ms",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for arm in study.ARMS:
        all_rows, linked_rows, redirect_rows = [results[f"{kind}/{arm}"] for kind in ("all", "linked", "redirect")]
        body.append(
            table_row(
                [
                    NAMES[arm],
                    f"{linked_rows['anyLeadWithPointer']}/{linked}",
                    f"{linked_rows['allLeadsWithPointers']}/{linked}",
                    f"{redirect_rows['anyLeadWithPointer']}/{redirects}",
                    f"{all_rows['origin']}/{n}",
                    all_rows["meanSourceTokens"],
                    all_rows["medianLookupMs"],
                ]
            )
        )
    activated = results["all/seed_links"]["activated"]
    unlinked = results["unlinked/seed_links"]
    body.extend(
        [
            "",
            f"The lookup followed a source reference on {activated}/{n} questions, "
            f"including {unlinked['activated']}/{unlinked['n']} whose official FAQ answer contained no "
            "eligible cross-file pointer. Those expansions may refer to neighboring or unrelated material. "
            "All eight arms ran against the same locally pinned dense encoder and lexical search index.",
            "",
            table_row(["Paired comparison on linked questions", "Wins", "Losses"]),
            table_row(["---", "---:", "---:"]),
        ]
    )
    for arm in study.ARMS[:-1]:
        s = result["paired"][f"linked/{arm}"]
        body.append(table_row([NAMES[arm], s["wins"], s["losses"]]))
    direct = artifacts.read(study.OUT / "direct-answer-sensitivity.json")["metrics"]
    body.extend(
        [
            "",
            "## How much of the direct FAQ answer remained?",
            "",
            "The link reader deliberately opens introductory lines from the referenced destination, "
            "so its strict destination score measures whether the navigation mechanism worked. "
            "A separately frozen check measured what that choice displaced. It tested every substantive "
            "line of the original FAQ answer apart from headings and lines containing a resolved "
            "cross-file pointer, giving each question equal weight.",
            "",
            table_row(
                [
                    "Reader",
                    "Direct lines returned on linked FAQs",
                    "Whole direct body on linked FAQs",
                    "Direct lines returned on unlinked FAQs",
                    "Whole direct body on unlinked FAQs",
                ]
            ),
            table_row(["---", "---:", "---:", "---:", "---:"]),
        ]
    )
    for arm in study.ARMS:
        first, other = [direct[f"{group}/{arm}"] for group in ("linked", "unlinked")]
        body.append(
            table_row(
                [
                    NAMES[arm],
                    f"{100 * first['meanFractionOfDirectLinesVisible']:.1f}%",
                    f"{first['complete']}/{first['n']}",
                    f"{100 * other['meanFractionOfDirectLinesVisible']:.1f}%",
                    f"{other['complete']}/{other['n']}",
                ]
            )
        )
    pairs = {(r["id"], r["arm"]): r for r in result["rows"]}
    packets = {r["id"]: r for r in artifacts.read(study.OUT / "packets.json")}
    base_url = f"https://github.com/django/django/blob/{rev}/docs/"
    for name, ref_value, raw_value in (("First gain", True, False), ("First reversal", False, True)):
        eligible = sorted(
            q
            for q in official
            if pairs[q, "seed_links"]["linkedQuestion"]
            and pairs[q, "seed_links"]["anyLeadWithPointer"] == ref_value
            and pairs[q, "seed_near"]["anyLeadWithPointer"] == raw_value
        )
        if eligible:
            q = eligible[0]
            gold = official[q]
            body.extend(
                [
                    "",
                    f"**{name} against adjacent text, by frozen question ID.** "
                    f"{packets[q]['question']} [Original FAQ]({base_url}{gold['doc']}#L{gold['line']})",
                ]
            )
    source = artifacts.read(artifacts.RECORDS / "non-wikipedia-first-turn-link-opportunity.json")
    ds = list(source["domains"].values())
    total = sum(d["standaloneQuestions"] for d in ds)
    multi = sum(d["withMultipleReferenceFiles"] for d in ds)
    bridge = sum(d["URLActuallyInCitedPassage"] for d in ds)
    body.extend(
        [
            "",
            "## Independent question audit",
            "",
            f"Across all {total} original standalone first turns in the available cloud, government and "
            f"financial MT-RAG collections, {multi} had multiple distinct files marked relevant. "
            f"On {bridge} of those questions, an original reference passage actually contained an "
            "unambiguously resolvable URL to a second referenced file. Relevant files can contain equivalent "
            "answers. This benchmark cannot establish a broad factual-answer gain from following document links.",
            "",
            "[Per-question comparison](django-editorial-links/comparison.json) · "
            "[Direct FAQ answer retention](django-editorial-links/direct-answer-sensitivity.json) · "
            "[Frozen editorial protocol](django-editorial-links/design.json) · "
            "[Original-question URL audit](non-wikipedia-first-turn-link-opportunity.json)",
            "",
        ]
    )
    out = artifacts.RECORDS / "django-editorial-links.md"
    value = "\n".join(body)
    if out.exists():
        assert out.read_text() == value
    else:
        out.write_text(value)
    print(out, flush=True)


if __name__ == "__main__":
    render()
