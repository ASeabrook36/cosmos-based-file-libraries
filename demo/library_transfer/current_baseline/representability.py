"""Distinguish v1 parser character loss from failing to retrieve characters its index preserves."""

from collections import Counter, defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage

from .trial import PANELS


def run(name):
    panel, _ = PANELS[name]
    out = study.root_for("current-v1-" + name)
    ev = ProofCoverage(panel)
    index = study.read(out / "chunk-audit.json")
    by_document = defaultdict(list)
    for z in index["sourceCharacterReceipts"]:
        doc = z["document"]
        for part in z["pieces"]:
            start = ev.starts[doc][part["line"] - 1] + part["column"]
            by_document[doc].append((start, start + part["end"] - part["start"]))
    merged = {}
    for doc, pieces in by_document.items():
        group = []
        for a, b in sorted(pieces):
            if group and (a <= group[-1][1] or not ev.texts[doc][group[-1][1] : a].strip()):
                group[-1] = (group[-1][0], max(group[-1][1], b))
            else:
                group.append((a, b))
        merged[doc] = group

    def lost_chars(doc, lo, hi):
        source = ev.texts[doc]
        out = []
        cursor = lo
        for a, b in merged.get(doc, []):
            if b <= cursor:
                continue
            if a >= hi:
                break
            if a > cursor:
                out.extend(c for c in source[cursor:a] if not c.isspace())
            cursor = max(cursor, b)
            if cursor >= hi:
                break
        out.extend(c for c in source[cursor:hi] if not c.isspace())
        return out

    details = []
    for q in sorted(ev.questions):
        if q not in ev.proofs:
            details.append(dict(id=q, allNativeChunksCanContainCompleteKey=None))
            continue
        absent = [sum((lost_chars(*span) for span in proof), []) for proof in ev.proofs[q]]
        best = min(absent, key=len)
        details.append(
            dict(id=q, allNativeChunksCanContainCompleteKey=not best, missingInClosestKnownProof=dict(Counter(best)))
        )
    retained = {z["id"] for z in details if z["allNativeChunksCanContainCompleteKey"]}
    rows = study.read(out / "source-verification.json")["rows"]
    summary = {
        arm: sum(r["id"] in retained and r["complete"] is True for r in rows if r["arm"] == arm)
        for arm in sorted({z["arm"] for z in rows})
    }
    data = dict(
        panel=panel,
        fullyRepresentable=len(retained),
        originallyScorable=len(ev.proofs),
        allQuestions=len(ev.questions),
        completeOnFullyRepresentable=summary,
        questions=details,
    )
    study.write_once(out / "representability.json", data)
    print(name, len(retained), len(ev.proofs), summary, flush=True)


if __name__ == "__main__":
    for k in PANELS:
        run(k)
