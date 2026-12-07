"""Locate the remaining answer failures after giving each observed reader its actual evidence."""

from collections import Counter, defaultdict

from demo.library_transfer.eval import study

from .family_transfer import load_stage


def bucket(rows, arms):
    by_source = defaultdict(list)
    by_question = defaultdict(list)
    by_family = defaultdict(list)
    counts = Counter()
    for (_, q), v in rows.items():
        by_source[v["source"]].append(v)
        by_question[q].append(v)
        by_family[v["genre"]].append(v)
        observed = [v[a] for a in arms]
        if any(x["supported"] for x in observed):
            counts["anyFullySupported"] += 1
            continue
        counts["allThreeMissed"] += 1
        if any(x["correct"] for x in observed):
            counts["oneOrMoreCorrectYetInsufficientlyCited"] += 1
        if any(x["witness"] is True for x in observed):
            counts["allMissedAtLeastOneReaderSawFullPublishedEvidence"] += 1
        elif all(x["witness"] is False for x in observed):
            counts["allMissedNoneSawFullPublishedEvidence"] += 1
        else:
            counts["allMissedNoPublishedWitness"] += 1
        if all(x.get("sourcePresent") is False for x in observed):
            counts["allMissedNoneReturnedTheBenchmarkSourceDocument"] += 1

    def ceiling(groups):
        return sum(max(sum(r[a]["supported"] for r in vs) for a in arms) for vs in groups.values())

    return dict(
        n=len(rows),
        fixed={a: sum(v[a]["supported"] for v in rows.values()) for a in arms},
        inSampleUpperByFamily=ceiling(by_family),
        inSampleUpperBySource=ceiling(by_source),
        inSampleUpperByQuestion=ceiling(by_question),
        inSampleUpperByQuestionAndModel=counts["anyFullySupported"],
        failureBreakdown=dict(counts),
    )


def run():
    reports = {}
    for name, stages, arms in (
        ("interactive", ["interactive-b", "interactive-c"], ("flat", "nearby", "structure")),
        (
            "wholeLibrary",
            ["mixed-relationships-library-a", "mixed-relationships-library-b"],
            ("flat", "nearby", "guarded"),
        ),
    ):
        rows = {}
        hashes = {}
        for s in stages:
            p = study.root_for(s)
            answers, sources, hashes[s] = load_stage(s, s[-1].upper())
            present = {}
            if name == "interactive":
                f = p / "agent-behavior.json"
                info = study.read(f)["episodes"]
                witness = {(v["tier"], v["id"], a): v["finalWitness"] for a, ls in info.items() for v in ls}
            else:
                f = study.RECORDS / "mixed-relationships/whole-library-evidence.json"
                info = study.read(f)["cases"]
                witness = {}
                for v in info:
                    for a in arms:
                        item = v["methods"][a + "/900"]
                        for tier in ("luna", "sol"):
                            key = (tier, v["id"], a)
                            witness[key] = item["fullProof"] if item["hasPublishedProof"] else None
                            present[key] = item["sourcePresent"] if item["hasPublishedProof"] else None
            hashes[s]["exposure"] = study.filehash(f)
            for (t, q), values in answers.items():
                assert (t, q) not in rows
                rows[t, q] = dict(genre=values["flat"]["genre"], source=sources[q])
                for a, v in values.items():
                    key = (t, q, a)
                    rows[t, q][a] = dict(**v, witness=witness[key], sourcePresent=present.get(key))
        groups = {"all": rows}
        for family in sorted({v["genre"] for v in rows.values()}):
            groups[family] = {k: v for k, v in rows.items() if v["genre"] == family}
        reports[name] = dict(stages=hashes, groups={n: bucket(rs, arms) for n, rs in groups.items()})
    study.write_once(
        study.RECORDS / "reader-choice-headroom.json",
        dict(
            studies=reports,
            meaning=(
                "Each ceiling chooses retrospectively using all actual answers and blind grades, and "
                "each groups both model tiers unless marked by model. No new search or generation. A "
                "full publisher witness is sufficient for the location metric, but a different "
                "passage may also support the answer. File counts are available only for the whole- "
                "library study. No alternative-evidence failure is classified as a proven retrieval "
                "error."
            ),
        ),
    )
    for k, s in reports.items():
        print(k, s["groups"]["all"], flush=True)


if __name__ == "__main__":
    run()
