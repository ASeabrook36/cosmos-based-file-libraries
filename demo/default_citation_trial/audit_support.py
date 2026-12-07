"""Check paired support claims against the original, model-visible lines and actual saved openings."""

import argparse
import hashlib
import re
from collections import Counter

import capture

from demo.row_header_trial.prepare import original_header
from demo.table_citation_lab.witness_audit import fmt, gold_for, literal


def audit():
    corpus = capture.corpus()
    source = {p.name: p.read_bytes() for p in corpus.glob("*.md")}
    digests = {d: hashlib.sha256(b).hexdigest() for d, b in source.items()}
    lines = {d: b.decode().splitlines() for d, b in source.items()}
    truth = capture.gold()
    needed = gold_for(corpus.parent, lines)
    review = capture.read(capture.OUT / "reviews.json")
    grades = {(r["tier"], r["id"], r["arm"]): r for r in review["rows"]}

    def checked_span(s):
        d, lo, hi = s["document"], s["start_line"], s["end_line"]
        if d not in lines or s.get("source_sha256") != digests[d] or not 1 <= lo <= hi <= len(lines[d]):
            return set()
        if s["text"].splitlines() != lines[d][lo - 1 : hi]:
            return set()
        return {(d, n) for n in range(lo, hi + 1)}

    output = []
    for tier in capture.MODELS:
        for qid, q in sorted(truth.items()):
            t = capture.read(capture.location(tier, qid, "verified") / "trace.json")
            src = capture.visible_sources(t)
            spans = [checked_span(s) for s in src]
            visible = set().union(*spans)
            before, refs = literal(t["answer"], lines, visible)
            after = before.copy()
            packet = t["tableCitations"]
            b = packet.get("binding") or {}
            if b:
                assert b["answer"] == t["answer"]
            offered = []
            for link, opening in zip(b.get("links", []), packet["openings"], strict=True):
                assert t["answer"][link["start"] : link["end"]] == link["reference"]
                data, header = opening["row"], opening["header"]
                row = checked_span(data)
                h = checked_span(header)
                assert row and len(h) == 1 and (row | h) <= visible
                assert data["document"] == header["document"] and header["end_line"] < data["start_line"]
                assert all(original_header(lines[d], n) == header["start_line"] for d, n in row)
                # Include the entire public opening. Compare verifier recognition against original answer references.
                after.update(row | h)
                offered.append(
                    dict(
                        reference=link["reference"],
                        header=header["citation"],
                        data=data["citation"],
                        addsHeader=not h <= before,
                        rowRecognizedLiterally=row <= before,
                    )
                )
            a, z = grades[tier, qid, "literal"], grades[tier, qid, "verified"]
            key = needed[qid]
            required_headers = set()
            for d, n in key:
                if n < len(lines[d]) and "|" in lines[d][n]:
                    next_cells = lines[d][n].strip().strip("|").split("|")
                    if all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell) for cell in next_cells):
                        required_headers.add((d, n))
            missing = key - before
            output.append(
                dict(
                    tier=tier,
                    id=qid,
                    kind=q["kind"],
                    sourceRecords=len(spans),
                    rejectedLookups=sum(
                        c.get("tool") == "lookup_rows" and any(
                            block.get("text") == "Unknown or stale table reference"
                            for block in (c.get("result") or {}).get("content", [])
                        )
                        for c in t["calls"]
                    ),
                    inexactSourceRecords=sum(not s for s in spans),
                    keyDelivered=needed[qid] <= visible,
                    keyCitedBefore=needed[qid] <= before,
                    keyCitedAfter=needed[qid] <= after,
                    onlyHeadersMissing=bool(missing) and missing <= required_headers,
                    newlyCoveredRequiredHeaders=fmt((after - before) & required_headers),
                    missingLiteral=fmt(needed[qid] - before),
                    missingDefault=fmt(needed[qid] - after),
                    newCoordinates=fmt(after - before),
                    openings=offered,
                    unverifiedLiteralRanges=[r["form"] for r in refs if not r["completeRangeVisible"]],
                    literalSupported=a["supported"],
                    verifiedSupported=z["supported"],
                    factualJudgmentChanged=a["correct"] != z["correct"],
                    gradeChangedWithSameCoordinates=a["supported"] != z["supported"] and before == after,
                )
            )
    grouped = {}
    for kind in ("table", "mixed", "prose", "all"):
        rows = [r for r in output if kind == "all" or kind == r["kind"]]
        grouped[kind] = dict(
            n=len(rows),
            literalSupported=sum(r["literalSupported"] for r in rows),
            defaultSupported=sum(r["verifiedSupported"] for r in rows),
            keyDelivered=sum(r["keyDelivered"] for r in rows),
            keyCitedBefore=sum(r["keyCitedBefore"] for r in rows),
            keyCitedAfter=sum(r["keyCitedAfter"] for r in rows),
            onlyHeadersMissing=sum(r["onlyHeadersMissing"] for r in rows),
            withNewRequiredHeader=sum(bool(r["newlyCoveredRequiredHeaders"]) for r in rows),
            withOpenedLinks=sum(bool(r["openings"]) for r in rows),
            withNewProof=sum(bool(r["newCoordinates"]) for r in rows),
            gradeFlipsWithNoEvidenceChange=sum(r["gradeChangedWithSameCoordinates"] for r in rows),
            rejectedLookups=sum(r["rejectedLookups"] for r in rows),
            factualJudgmentFlips=sum(r["factualJudgmentChanged"] for r in rows),
            addedHeaderLinks=sum(lnk["addsHeader"] for r in rows for lnk in r["openings"]),
        )
    return dict(
        groups=grouped,
        byAnswer=output,
        sourceBytes=sum(map(len, source.values())),
        documents=len(source),
        fileLines={d: len(s) for d, s in lines.items()},
        questionCounts=dict(Counter(q["kind"] for q in truth.values())),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    a = cli.parse_args()
    result = audit()
    target = capture.OUT / "source-support-audit.json"
    if a.verify:
        assert result == capture.read(target)
    else:
        capture.save(target, result)
    for name, row in result["groups"].items():
        print(name, row)
