"""Counterfactual same-query checks for the held-out three-policy transfer replay."""

from collections import defaultdict

from run_hard_transfer import ARMS
from run_pilot import citations, delivered_span

from fli_demo.section_row_links_mcp import ARM, AnchoredLibrary, topic


class TransferComparison:
    def __init__(self, corpus, clients, docs):
        self.clients = clients
        self.docs = docs
        self.anchor = AnchoredLibrary(corpus)
        self.queries = {}
        self.openings = defaultdict(dict)
        self.changed_cites = {}

    def selection(self, query):
        if query in self.queries:
            return self.queries[query]
        args = {"query": query}
        comparisons = {arm: self.clients[arm].call("find_sections", args) for arm in ARMS}
        control = comparisons["global_evidence"]
        original = self.clients["global_evidence"].call("search_passages", args)["sources"]
        for result in comparisons.values():
            assert result["sections"] == control["sections"] and len(result["sources"]) == len(control["sources"]) <= 2
            hits = [s["citation"] for s in original + result["sources"]]
            assert len(set(hits)) == len(hits)
        supplemental = comparisons[ARM]["sources"]
        assert control["sources"][:1] == supplemental[:1], "Lost global anchor"
        traced = self.anchor.extra(query)
        assert [s for s, reason in traced] == supplemental
        for s, reason in traced:
            if reason["kind"] == "global_rank":
                assert s == control["sources"][reason["rank"] - 4]
                continue
            (origin,) = citations(reason["source_line"])
            (target,) = citations(reason["target_line"])
            (seed,) = (r for r in original if r["citation"] == reason["seed_citation"])
            assert delivered_span(origin, [seed]) and delivered_span(target, [s])
            assert origin[0] != target[0] and origin[1] == origin[2] and target[1] == target[2]
            source_text = self.docs[origin[0]][origin[1] - 1]
            assert reason["literal"] in source_text
            if reason["kind"] == "shared_code":
                assert reason["literal"] in self.docs[target[0]][target[1] - 1]
            context = reason["target_context_line_numbers"]
            assert target[1] in context and all(1 <= n <= len(self.docs[target[0]]) for n in context)
            context_text = " ".join(self.docs[target[0]][n - 1] for n in context)
            assert set(reason["source_query_terms"]) == topic(query) & topic(source_text)
            assert set(reason["target_query_terms"]) == topic(query) & topic(context_text)
        result = {arm: [s["citation"] for s in packet["sources"]] for arm, packet in comparisons.items()}
        result["anchoredTrace"] = [reason for _, reason in traced]
        self.queries[query] = result
        return result

    def trial(self, row, packets, listed):
        q, arm = row["id"], row["arm"]
        opening = sorted(k for k, first in listed.items() if first is not None and first <= 1)
        entry = self.openings[q]
        assert entry.setdefault(arm, opening) == opening
        entry["openingQuery"] = row["actions"][1]["arguments"]["query"]
        added, other = [], []
        for action, packet in zip(row["actions"], packets, strict=True):
            if action["name"] != "find_sections" or "error" in packet:
                other.extend(packet.get("sources", []))
                continue
            matched = self.selection(action["arguments"]["query"])
            assert [s["citation"] for s in packet["sources"]] == matched[arm]
            for s in packet["sources"]:
                (other if s["citation"] in matched["global_evidence"] else added).append(s)
        if arm == ARM:
            self.changed_cites[f"{q}-{row['repeat']}"] = sorted(
                f"{c[0]}:L{c[1]}-L{c[2]}"
                for c in citations(row["answer"])
                if delivered_span(c, added) and not delivered_span(c, other)
            )

    def report(self):
        def changed(selection):
            return selection[ARM] != selection["global_evidence"]

        return {
            "distinctSectionQueries": len(self.queries),
            "queriesWithDifferentAnchoredOriginals": sum(changed(q) for q in self.queries.values()),
            "openingQuestionsWithDifferentAnchoredOriginals": sum(
                changed(self.queries[o["openingQuery"]]) for o in self.openings.values()
            ),
            "openingCompleteListedClaimsByQuestion": dict(sorted(self.openings.items())),
            "citationsOnlyInNewAnchoredSupplements": dict(sorted(self.changed_cites.items())),
            "selectionsByQuery": self.queries,
        }
