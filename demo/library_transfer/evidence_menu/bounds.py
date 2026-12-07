"""Exhaustively search the legal menu combinations for a gold-informed ceiling, using only the offline key."""

import argparse
import itertools
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis
from demo.library_transfer.allocator.history import Original
from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import slices

from .reader import BUDGET, MAX_READS, batch_open


class Coverage:
    def __init__(self, corpus):
        self.lines = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*.md")}
        self.files = {doc: Original(lines) for doc, lines in self.lines.items()}
        self.by_line = defaultdict(list)
        self.atoms = {}
        for doc, lines in self.lines.items():
            for n, line in enumerate(lines, 1):
                for a, b in slices(line) if line.strip() else ():
                    k = len(self.atoms)
                    self.atoms[doc, n, a, b] = 1 << k
                    self.by_line[doc, n].append((a, b, 1 << k))

    def viewmask(self, sources):
        m = 0
        for s in sources:
            m |= self.atoms[s["document"], s["start_line"], s["start_char"], s["end_char"]]
        return m

    def reference(self, ref):
        doc = ref["document"]
        lo, hi = ref["start_line"], ref["end_line"]
        original = self.files[doc]
        if not ref.get("quote"):
            ref = {**ref, "quote": "\n".join(self.lines[doc][lo - 1 : hi])}
        masks = []
        for start, end in original.matches(ref):
            m = 0
            for n in range(lo, hi + 1):
                origin = original.offsets[n - 1]
                for a, b, bit in self.by_line[doc, n]:
                    if origin + a < end and origin + b > start:
                        m |= bit
            if m:
                masks.append(m)
        return masks

    def facts(self, q):
        return [
            [
                [self.reference(ref) for ref in variant]
                for variant in [fact["evidence"], *fact.get("alternatives", [])]
                if variant
            ]
            for fact in q["facts"]
        ]


def score(facts, seen):
    return sum(
        any(all(any(seen & mask == mask for mask in choices) for choices in branch) for branch in fact)
        for fact in facts
    )


def compute(panel):
    parent = study.root_for(panel)
    d, _ = study.verify_seal(parent)
    f = study.ROOT / d["fixture"]
    corpus = f / "corpus"
    coverage = Coverage(corpus)
    qmap = {q["id"]: q for q in study.read(f / "gold.json")}
    stage = study.root_for("menu-" + panel)
    menus = study.read(stage / "menus.json")
    report = []
    for m in menus:
        q = qmap[m["id"]]
        facts = coverage.facts(q)
        if not all(facts):
            continue
        opts = m["options"]
        costs = [o["price"] for o in opts]
        masks = [coverage.viewmask(o["view"]["sources"]) for o in opts]
        union = 0
        for mask in masks:
            union |= mask
        n = len(facts)
        best = (-1, 0)
        selection = []
        for sz in range(1, MAX_READS + 1):
            for inds in itertools.combinations(range(len(opts)), sz):
                cost = sum(costs[i] for i in inds)
                if cost > BUDGET or (best[0] == n and cost >= -best[1]):
                    continue
                mask = 0
                for i in inds:
                    mask |= masks[i]
                value = (score(facts, mask), -cost)
                if value > best:
                    best = value
                    selection = [opts[i]["id"] for i in inds]
        actual = batch_open(m, selection, corpus)
        ranked = batch_open(m, [o["id"] for o in opts], corpus)
        union_view = {"sources": [s for o in opts for s in o["view"]["sources"]]}

        def checked(p, q=q, facts=facts):
            actual_facts = sum(
                analysis.packet_result({"facts": [fact]}, p, coverage.lines)["wholeWitnessesExposed"]
                for fact in q["facts"]
            )
            assert actual_facts == score(facts, coverage.viewmask(p["sources"])), (panel, q["id"])
            return actual_facts

        reachable = checked(union_view)
        assert best[0] == checked(actual) and reachable == score(facts, union)
        ordered = checked(ranked)
        report.append(
            dict(
                id=q["id"],
                genre=q["genre"],
                facts=n,
                unionFacts=reachable,
                feasibleFacts=best[0],
                rankFacts=ordered,
                oracleSelections=selection,
                oracleActualTokens=actual["tokens"],
                rankActualTokens=ranked["tokens"],
                options=len(opts),
            )
        )
    result = {
        "scope": "Offline oracle only, after the menus were built from neutral questions. Every legal combination "
        "of at most six options at a combined listed cost of at most 900 tokens is considered. Gold selects a "
        "most complete, then cheapest combination. Reopen the winning original ranges and independently verify "
        "each fact with the packet scorer. The rank-only control opens affordable options in their initial order.",
        "queries": len(menus),
        "keyed": len(report),
        "optionsSHA256": study.filehash(stage / "menus.json"),
        "completeAcrossAllOptions": sum(r["unionFacts"] == r["facts"] for r in report),
        "completeWithFeasibleSelection": sum(r["feasibleFacts"] == r["facts"] for r in report),
        "completeWithRankOnly": sum(r["rankFacts"] == r["facts"] for r in report),
        "meanRawTokensRankOnly": round(mean(r["rankActualTokens"] for r in report), 1),
        "rows": report,
    }
    study.write_once(stage / "menu-bound.json", result)
    print(panel, {k: v for k, v in result.items() if k not in ("scope", "rows")})
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel")
    compute(p.parse_args().panel)
