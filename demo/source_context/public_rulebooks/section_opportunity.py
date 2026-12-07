"""Map missing WCA evidence to passages, adjacent lines, owning sections and ranked documents."""

import argparse
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from evidence_audit import Evidence, digest, load, rows_to_lines, save

from fli_demo.publisher_metadata_mcp import library

PLANS = ("plain", "context", "governing_context", "publisher_context", "nearby2", "nearby6", "sections", "documents")


class Opportunity:
    def __init__(self, study):
        self.data = Evidence(study)
        self.libs = {a: library(self.data.corpus, a) for a in PLANS[:4]}
        self.query_cache = {}
        self.originals = {
            f: (self.data.corpus / f).read_bytes().decode().splitlines(keepends=True) for f in self.data.lines
        }
        self.line_bytes = {
            (f, n): len(line.encode()) for f, lines in self.originals.items() for n, line in enumerate(lines, 1)
        }
        self.full_doc = {f: frozenset((f, n) for n in range(1, len(lines) + 1)) for f, lines in self.data.lines.items()}

    def query(self, q):
        if q in self.query_cache:
            return self.query_cache[q]
        packets = {}
        for arm, lib in self.libs.items():
            try:
                packets[arm] = lib.search(q)
            except ValueError as err:
                # The stdio client returns a validation error as structured data.
                packets[arm] = {"error": str(err)}
            for s in packets[arm].get("sources", []):
                name, lo, hi = s["document"], s["start_line"], s["end_line"]
                assert 1 <= lo <= hi <= len(self.originals[name])
                assert s["text"] == "".join(self.originals[name][lo - 1 : hi])
                assert s["source_sha256"] == self.data.sources[name]["sha256"]
        assert all(v.get("error") == packets["plain"].get("error") for v in packets.values())
        first = packets["plain"].get("sources", [])
        assert all(v.get("sources", [])[: len(first)] == first for v in packets.values())
        assert packets["governing_context"] == packets["context"]
        views = {k: rows_to_lines(v.get("sources", [])) for k, v in packets.items()}
        views.update({k: set() for k in PLANS[4:]})
        for h in first:
            sec = self.libs["plain"].sections[h["reference"]]
            doc = sec.document.name
            for distance in (2, 6):
                lo = max(sec.start, h["start_line"] - distance)
                hi = min(sec.end, h["end_line"] + distance)
                views[f"nearby{distance}"].update((doc, n) for n in range(lo, hi + 1))
            views["sections"].update((doc, n) for n in range(sec.start, sec.end + 1))
            views["documents"].update(self.full_doc[doc])
        self.query_cache[q] = packets, views
        return packets, views

    def evaluate(self, id_, calls, observed_arm=None):
        evidence = {k: set() for k in PLANS}
        source_bytes = Counter()
        for obs in calls:
            packets, views = self.query(obs["arguments"]["query"])
            if observed_arm is not None:
                assert packets[observed_arm] == obs["result"]
            for k, lines in views.items():
                source_bytes[k] += sum(self.line_bytes[line] for line in lines)
                evidence[k].update(lines)
        case = self.data.keys[id_]
        flags = {a: self.data.conditions(case, lines) for a, lines in evidence.items()}
        levels = ("plain", "nearby2", "nearby6", "sections", "documents")
        by_claim = {}
        for id_ in flags["plain"]:
            body_fit = next(
                (a for a in levels if flags[a][id_]["allListedRuleRangesInNamedEdition"]), "unrankedDocument"
            )
            by_claim[id_] = body_fit
        columns = {}
        for method, claims in flags.items():
            columns[method] = {
                "allAnnotatedRanges": sum(c["allListedRanges"] for c in claims.values()),
                "allSubstantiveRanges": sum(c["allListedRuleRangesInNamedEdition"] for c in claims.values()),
                "sameTextAnyEdition": sum(c["allRuleRangesVerbatimInSomeEdition"] for c in claims.values()),
                "editionStamps": sum(c["allRequiredEditionStamps"] is True for c in claims.values()),
                "sourceBytes": source_bytes[method],
            }
        return {
            "positiveClaims": len(by_claim),
            "calls": len(calls),
            "firstCompleteSubstantiveScope": by_claim,
            "methods": columns,
        }

    def close(self):
        for lib in self.libs.values():
            lib.db.close()


def total(rows):
    methods = {}
    for plan in PLANS:
        metrics = [r["methods"][plan] for r in rows]
        out = Counter()
        for item in metrics:
            out.update(item)
        methods[plan] = {**out, "medianSourceBytesPerTrajectory": statistics.median(i["sourceBytes"] for i in metrics)}
    return {
        "trajectories": len(rows),
        "positiveClaimOpportunities": sum(r["positiveClaims"] for r in rows),
        "calls": sum(r["calls"] for r in rows),
        "firstCompleteSubstantiveScope": Counter(k for r in rows for k in r["firstCompleteSubstantiveScope"].values()),
        "methods": methods,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("study", "primary-work", "development-work", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    audit = Opportunity(a.study)
    per_model = defaultdict(list)
    traces = []
    try:
        openings = {k: audit.evaluate(k, [{"arguments": {"query": v["question"]}}]) for k, v in audit.data.keys.items()}
        for work in (a.primary_work, a.development_work):
            for f in sorted(work.glob("*/*/answers/*.json")):
                model, arm = f.parts[-4:-2]
                raw = load(f)
                got = audit.evaluate(raw["id"], raw["observations"], arm)
                per_model[model, arm].append(got)
                traces.append(
                    {
                        "model": model,
                        "arm": arm,
                        "id": raw["id"],
                        "repeat": raw["repeat"],
                        "queriesSHA256": [digest(o["arguments"]["query"].encode()) for o in raw["observations"]],
                        "firstCompleteSubstantiveScope": got["firstCompleteSubstantiveScope"],
                    }
                )
        assert all(len(v) == 42 for v in per_model.values()) and len(per_model) == 8
        output = {
            "method": "Replay every actual query string under the four readers, holding reformulations fixed. "
            "Nearby expands by up to two or six physical source lines on either side of each passage within "
            "its directly owning section. Sections enumerate every line in each hit's owning section; documents "
            "enumerate every line in every ranked document without transport caps. These are reachability ceilings "
            "and hypothetical source bytes, not new answer comparisons. Each raw source byte is counted at most "
            "once per call, including line endings. Real packets also have metadata and prompt overhead. "
            "Counts describe exact annotated ranges; an equivalent citation may support the same fact.",
            "studyManifestSHA256": digest((a.study / "evaluation/manifest.json").read_bytes()),
            "sameGoverningAndOriginalContextOnAllQueries": True,
            "distinctQueryStrings": len(audit.query_cache),
            "opening": total(list(openings.values())),
            "openingByQuestion": openings,
            "actualModelTrajectories": {f"{m}/{r}": total(v) for (m, r), v in per_model.items()},
            "individualTrajectoryScopes": traces,
            "modelCalls": 0,
            "azureRequests": 0,
        }
        save(a.output, output)
        print("distinct queries", len(audit.query_cache), "opening", output["opening"]["firstCompleteSubstantiveScope"])
    finally:
        audit.close()


if __name__ == "__main__":
    main()
