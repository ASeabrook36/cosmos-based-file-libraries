"""Evaluator-only exact source-proof coverage using every frozen, available full alternative."""

from collections import defaultdict
from itertools import product

from demo.library_transfer.minimal_evidence.exposure import packet_ranges

from .census import BASE, DEMO, OUT, SOURCE, Documents, read, sha
from .short_proof import fixtures

GEOMETRY_SEAL = "12fe62f02500b732a2422a621e64189bd6ad92ea67660a4a0572501b80c60bad"


class ProofCoverage:
    """Create once per panel; score returns True, False or None for an unscorable question."""

    def __init__(self, panel):
        seal = read(OUT / "source-lock.json")
        if seal["sha256"] != GEOMETRY_SEAL:
            raise ValueError("Evidence geometry version differs from the sealed evaluation.")
        roots = {"Primary": SOURCE, **fixtures(), **{"Hotpot-" + p: BASE / "hotpot" / p for p in "AB"}}
        root = roots[panel]
        src = Documents(root / "corpus")

        def checked(path):
            if path.parent == OUT:
                expect = seal["files"][path.name]
            else:
                expect = seal["sourceFiles"][str(path.relative_to(DEMO.parents[1]))]
            if sha(path.read_bytes()) != expect:
                raise ValueError(f"Source annotation has changed: {path.name}")
            return read(path)

        locations = checked(OUT / "panel-files.json")[panel]
        self.documents = {}
        self.starts = {}
        self.texts = {}
        for name, expected in locations.items():
            path = root / "corpus" / name
            if sha(path.read_bytes()) != expected:
                raise ValueError(f"Source text has changed: {name}")
            text = path.read_text()
            lines = text.splitlines(keepends=True)
            off = []
            start = 0
            for ln in lines:
                off.append(start)
                start += len(ln)
            self.documents[name] = (text.splitlines(), expected)
            self.starts[name] = off
            self.texts[name] = text
        rr = [r for r in checked(OUT / "rows.json") if r["panel"] == panel]
        eligible = {
            r["id"]
            for r in rr
            if r["geometry"]
            in {
                "fits_190",
                "fits_425_only",
                "separated_within_document",
                "over_425_dense_witness",
                "multiple_documents",
            }
        }
        self.questions = {r["id"] for r in rr}
        proofs = defaultdict(set)

        def retain(qid, spans):
            if qid in eligible and spans:
                proofs[qid].add(tuple(sorted({(s.segment, s.a, s.b) for s in spans})))

        def annotated(qid, facts):
            alternatives = []
            for f in facts:
                if f.get("status", "available") != "available":
                    return
                choices = [
                    tuple(src.span(w) for w in group)
                    for group in [f.get("evidence"), *f.get("alternatives", [])]
                    if group
                ]
                if not choices:
                    return
                alternatives.append(choices)
            for combination in product(*alternatives):
                retain(qid, [s for chosen in combination for s in chosen])

        keys = [root / "gold.json"]
        if panel == "Primary":
            # Both independently audited keys are bound by the source-side minimal evidence lock.
            lock = checked(DEMO / "minimal_evidence/lock.json")
            for name, field in (("gold.json", "keySHA256"), ("question-composite.json", "compositeKeySHA256")):
                key = DEMO / "minimal_evidence" / name
                if sha(key.read_bytes()) != lock[field]:
                    raise ValueError("Primary strict witness key differs from its lock.")
                for q in read(key):
                    annotated(q["id"], q["facts"])
        for path in keys:
            for q in checked(path):
                annotated(q["id"], q["facts"])
        if panel == "Published-A":
            for q in checked(DEMO / "scoped/finance-a-witnesses.json")["questions"]:
                annotated(q["id"], q["facts"])
        decisions = checked(OUT / "short-proof-verification.json")["decisions"]
        for q in checked(OUT / "short-proof-proposals.json")["rows"]:
            if q["panel"] == panel:
                for candidate in q["proofs"]:
                    if decisions.get(candidate["id"], {}).get("judgment") in {"sufficient", "sufficient_inference"}:
                        assert candidate["spans"] and not candidate["missing"]
                        retain(q["id"], [src.span(s) for s in candidate["spans"]])
        assert set(proofs) == eligible, (panel, set(proofs) ^ eligible)
        self.proofs = {q: sorted(items) for q, items in proofs.items()}

    def score(self, question_id, packet):
        if question_id not in self.questions:
            raise KeyError(question_id)
        if question_id not in self.proofs:
            return None
        visible = defaultdict(list)
        for (doc, line), pieces in packet_ranges(packet, self.documents).items():
            start = self.starts[doc][line - 1]
            visible[doc].extend((start + lo, start + hi) for lo, hi in pieces)
        for doc in visible:
            visible[doc].sort()

        def present(doc, lo, hi):
            original = self.texts[doc]
            needed = lo
            for a, b in visible.get(doc, []):
                if b <= needed:
                    continue
                if a > hi or original[needed:a].strip():
                    break
                needed = max(needed, b)
                if needed >= hi:
                    return True
            return not original[needed:hi].strip()

        return any(all(present(*span) for span in proof) for proof in self.proofs[question_id])
