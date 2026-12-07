"""Compare the same source proof and retrieval policy before and after the user selects its original file."""

from collections import Counter
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_tree.score import interval

from . import search


def report():
    reports = {s: study.read(search.ROOT / (s + "-evidence.json")) for s in ("whole-library", "scoped")}
    rows = []
    pairs = []
    for scope, d in reports.items():
        for group in ("all", "A", "B", "enriched-links", "without-link-enrichment", "same_subject_revision"):
            for cap in (900, 1900):
                methods = d["groups"][group]
                guarded = methods[f"guarded/{cap}"]
                rows.append(
                    [
                        scope,
                        group,
                        cap,
                        guarded["n"],
                        guarded["traceable"],
                        guarded["joins"],
                        *[methods[f"{a}/{cap}"]["fullyCovered"] for a in search.METHODS],
                        round(guarded["meanTokens"], 1),
                        round(guarded["medianMs"], 2),
                    ]
                )
            cases = [
                c
                for c in d["cases"]
                if group == "all"
                or c["panel"] == group
                or c["cohort"] == group
                or group == "enriched-links"
                and c["cohort"] == "linked"
                or group == "without-link-enrichment"
                and c["cohort"] != "linked"
            ]
            for cap in (900, 1900):
                for b in ("flat", "nearby"):
                    delta = [
                        int(c["methods"][f"guarded/{cap}"]["fullProof"]) - int(c["methods"][f"{b}/{cap}"]["fullProof"])
                        for c in cases
                        if c["methods"][f"guarded/{cap}"]["hasPublishedProof"]
                    ]
                    pairs.append(
                        [
                            scope,
                            group,
                            cap,
                            b,
                            len(delta),
                            delta.count(1),
                            delta.count(-1),
                            round(100 * mean(delta), 1),
                            interval(delta),
                        ]
                    )
    revisions = Counter()
    eg = []
    for p in "AB":
        base = search.ROOT / p
        assert study.filehash(base / "whole-library/sources.json.gz") == study.filehash(base / "scoped/sources.json.gz")
        archive = study.read(base / "scoped/scope-documents.json")
        scopes = {r["id"]: r for r in study.read(base / "scope.json")}
        for cid, ds in archive.items():
            if scopes[cid]["sourceTable"] is not None:
                eg.append(len(ds))
            else:
                assert ds == [scopes[cid]["sourceDocument"]]
            revisions[scopes[cid]["originalScope"]] += 1
    md = [
        "# Do source links help after a user has selected a file or table?",
        "The 96 original questions span two disjoint mixed test libraries. Forty questions start on an original "
        "table. All five readers can search that table and the text of the sources its cells link to. "
        "The other 56 questions start on exactly one supplied file revision. Every permitted source has the same bytes "
        "as in whole-library search. The common scorer checks all cited spans against those originals. "
        "Twelve stories lack published evidence offsets, and one article has a null annotation. The source metric "
        "retains those 13 in the workload and reports its 83 scorable questions separately.",
        f"The known-table scope contained {min(eg)}–{max(eg)} files including its original table. Full and scoped "
        "search reused the same vectors, cutoffs, question wording, citation renderer and two token limits.",
        table(
            [
                "Scope",
                "Group",
                "Cap",
                "Questions",
                "Scorable",
                "Guard joined",
                "Flat",
                "Nearby",
                "Independent units",
                "Always linked",
                "Guarded",
                "Mean guarded tokens",
                "Median guarded ms",
            ],
            [r for r in rows if r[1] in ("all", "enriched-links", "without-link-enrichment")],
        ),
        "A source link is an additional access path for a table. The single-file ordinary cases have no eligible "
        "cross-file pair, so the guarded reader returns the identical conventional flat packet in all 56. "
        "Opening the known ordinary file can still help every policy by removing competing files. Unconditional "
        "links alone yield no evidence on these ordinary files.",
        table(
            [
                "Scope",
                "Group",
                "Cap",
                "Control",
                "Scorable",
                "Guard wins",
                "Guard losses",
                "Net points",
                "95% interval",
            ],
            [r for r in pairs if r[1] in ("all", "enriched-links", "without-link-enrichment") and r[2] == 900],
        ),
        "Intervals resample original question-file pairs. The linked-table cases were deliberately "
        "selected for source-link opportunities. These fractions describe the tested mixture and are not a prevalence "
        "estimate for customer file libraries. The comparison measures what source text was retrieved. Its scoped "
        "sensitivity used zero native answer calls.",
    ]
    study.write_once(search.ROOT / "scoped-comparison.json", dict(documents=dict(revisions), rows=rows, paired=pairs))
    (search.ROOT / "scoped-comparison.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    report()
