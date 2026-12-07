"""Distinguish missing search candidates from evidence lost inside the 900-token opening."""

from collections import Counter, defaultdict
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, reader
from demo.library_transfer.natural_questions.outcomes import covers, merge
from demo.library_transfer.paper_tree.pack import subtract
from demo.library_transfer.reader.engine import tokens

from . import evidence, native, search

DEPTHS = (3, 5, 10, 20, 50, 100)


def merged_spans(texts, spans):
    by_doc = defaultdict(list)
    for d, a, b in spans:
        by_doc[d].append((a, b))
    return {d: merge(xs, texts[d]) for d, xs in by_doc.items()}


def witness(lib, texts, ref, pool):
    covered = merged_spans(texts, (s for candidate in pool for s in candidate))
    goals = []
    for fact in ref["facts"]:
        choices = []
        for refs in [fact["evidence"], *fact.get("alternatives", [])]:
            if refs and all(covers((s["start"], s["end"]), covered.get(s["document"], [])) for s in refs):
                spans = [reader.Span(s["document"], s["start"], s["end"]) for s in refs]
                assert all(texts[s.document][s.start : s.end] == q["quote"] for s, q in zip(spans, refs, strict=True))
                choices.append((sum(tokens(lib.card(s)) for s in spans), spans))
        if not choices:
            return None
        goals.extend(min(choices, key=lambda c: c[0])[1])
    return goals or None


def whole_passages(lib, texts, goals, pool):
    target = merged_spans(texts, [(v.document, v.start, v.end) for v in goals])
    seen = defaultdict(list)
    rest = [tuple(reader.Span(*x) for x in group) for group in pool if any(s[0] in target for s in group)]
    selected = []
    while rest:

        def new_letters(group):
            add = 0
            for part in group:
                for a, b in target.get(part.document, []):
                    for lo, hi in subtract(max(a, part.start), min(b, part.end), seen[part.document]):
                        add += len(texts[part.document][lo:hi].strip())
            return add

        costs = [sum(tokens(lib.card(s)) for s in group) for group in rest]
        coverage = [new_letters(group) for group in rest]
        if not any(coverage):
            break
        i = max(range(len(rest)), key=lambda n: coverage[n] / max(1, costs[n]))
        group = rest.pop(i)
        selected.append(group)
        for s in group:
            seen[s.document].append((s.start, s.end))
    return lib.pack(selected, 900)


def run():
    ranks = {}
    stats = defaultdict(Counter)
    costs = defaultdict(list)
    output = []
    proofs = study.read(search.ROOT / "whole-library-evidence.json")["cases"]
    openings = {r["id"]: r["methods"] for r in proofs}
    for panel in "AB":
        root = search.ROOT / panel
        dest = root / "candidate-depth"
        seal = study.read(dest / "seal.json")
        assert seal["rankings"] == study.filehash(dest / "rankings.json.gz")
        ranks[panel] = study.filehash(dest / "seal.json")
        sec = study.read(root / "eval/gold.json")
        keys = {q["id"]: q for q in sec}
        src = outcomes.load(root / "whole-library/sources.json.gz")
        texts = src["texts"]
        lib = reader.Library([])
        for doc, t in texts.items():
            lib.register(doc, src["titles"][doc], t.split("\n"), src["origins"][doc])
        answers = study.read(study.root_for(native.stage(panel)) / "reviews.json")["rows"]
        recorded = defaultdict(list)
        for a in answers:
            recorded[a["id"], a["tier"]].append(a["supported"])
        for q in outcomes.load(dest / "rankings.json.gz"):
            uid = q["id"]
            key = keys[uid]
            opening = openings[uid]
            if not opening["flat/900"]["hasPublishedProof"]:
                continue
            assert all(len(recorded[uid, t]) == 3 for t in ("luna", "sol"))
            hard_models = sum(not any(recorded[uid, t]) for t in ("luna", "sol"))
            missed_evidence = not any(opening[arm + "/900"]["fullProof"] for arm in native.ARMS)
            for arm, groups in q["methods"].items():
                for k in DEPTHS:
                    pool = groups[:k]
                    goals = witness(lib, texts, key, pool)
                    certificate = False
                    reordered = None
                    n_tokens = None
                    if goals:
                        pack = lib.pack([goals], 900)
                        certificate = evidence.assess(texts, key, pack)["fullProof"]
                        n_tokens = pack["tokens"]
                        if k == 20:
                            reordered = evidence.assess(texts, key, whole_passages(lib, texts, goals, pool))[
                                "fullProof"
                            ]
                    elif k == 20:
                        reordered = False
                    by = {"all": 1, panel: 1, key["genre"]: 1}
                    if hard_models and missed_evidence:
                        by.update(missedQuestions=1, missedModelAnswers=hard_models)
                    for group, n in by.items():
                        saved = stats[group, arm, k]
                        saved["n"] += n
                        saved["fullInCandidates"] += n * bool(goals)
                        saved["extractFits900"] += n * bool(certificate)
                        if k == 20:
                            saved["reorderedIntactFits900"] += n * bool(reordered)
                        if n_tokens is not None:
                            costs[group, arm, k].extend([n_tokens] * n)
                    output.append(
                        dict(
                            id=uid,
                            panel=panel,
                            genre=key["genre"],
                            scope="library",
                            hardModels=hard_models,
                            missingFromAllThreeOpenings=missed_evidence,
                            arm=arm,
                            depth=k,
                            pool=bool(goals),
                            selectedSourceFits=certificate,
                            reorderedFits=reordered,
                            selectedTokens=n_tokens,
                        )
                    )
    groups = {}
    for (g, a, k), v in stats.items():
        grouped = groups.setdefault(g, {}).setdefault(a, {})
        grouped[str(k)] = dict(**v, meanConstructedSourceTokens=mean(costs[g, a, k]) if costs[g, a, k] else None)
    study.write_once(
        search.ROOT / "candidate-depth-results.json",
        dict(
            rankSeals=ranks,
            groups=groups,
            meaning=(
                "Only 83 questions have complete published positive evidence. The missed subset "
                "contains the questions and model answers for which all three real readers failed "
                "and no actual opening had the full publisher evidence. Candidate union and a pack "
                "of known original witness snippets are diagnostics using labels after freezing. At "
                "depth 20, greedily reordering intact candidate groups gives an attainable 900-token "
                "evidence packet; the construction can miss other valid permutations and is not an "
                "answering system. Each count of groups can cover different source lengths across "
                "methods. No generated answer accuracy is inferred."
            ),
        ),
    )
    reader.store(search.ROOT / "candidate-depth-cases.json.gz", output)
    for g in ("all", "missedQuestions", "missedModelAnswers"):
        print(g, groups[g]["flat"]["20"], flush=True)


if __name__ == "__main__":
    run()
