"""Recompute source witnesses on the sealed matched 240-token tool responses and validate all compact addresses."""

import json
from collections import defaultdict
from statistics import mean

from demo.library_transfer.eval import financial_wire_native as trial
from demo.library_transfer.eval import study
from demo.library_transfer.mcp_display import GUIDE, AgentView, normalize
from demo.library_transfer.reader.engine import tokens
from fli_demo.section_mcp import encoded


def verify():
    design, qs = study.verify_seal(trial.OUT)
    fixture = study.ROOT / design["fixture"]
    original = trial.wire.original
    assert study.filehash(trial.trial.ORIGINAL) == original.SOURCE_SHA
    raw = {s["table"]["uid"]: s for s in json.loads(trial.trial.ORIGINAL.read_bytes())}
    subjects = {r["id"]: r for r in study.read(fixture / "sample.json")["rows"]}
    upstream = {}
    for loc in (
        study.root_for("numeric-table-opportunity") / "source-opportunity.json",
        study.root_for("typed-table-percent") / "coordinate-oracle.json",
    ):
        upstream.update({p["id"]: p["zeroBasedSourceCells"] for p in study.read(loc)["questions"]})
    registry = study.read(trial.OUT / "reopened.json")
    receipts = []
    for qid, q in qs.items():
        sub = subjects[qid]
        doc = sub["document"]
        file = fixture / "corpus" / doc
        assert study.filehash(file) == sub["sourceSHA256"]
        lines = file.read_text().splitlines()
        grid, spans, originals = original.source_grid(raw[sub["upstream"]]["table"]["table"])
        assert originals == lines[1 : len(grid) + 1]
        operands = {tuple(k) for k in upstream[qid]}
        cols = {c for _, c in operands} | {0}
        proof = operands | {(r, 0) for r, _ in operands}
        for r in range(original.heading_count(grid)):
            valued = [c for c, v in enumerate(grid[r]) if v]
            proof.update((r, c) for c in valued if c in cols or len(valued) == 1)
        for arm in trial.ARMS:
            p = q[arm]
            origin = p["originalResponse"]
            host = AgentView()
            compact = host.render(origin)
            assert json.loads(p["text"].removeprefix(GUIDE + "\n")) == compact
            assert GUIDE + "\n" + encoded(compact) == p["text"] and tokens(p["text"]) == p["tokens"] <= trial.CAP
            assert normalize(host.expand(compact)) == normalize(origin)
            assert set(p["aliases"]) == set(host.citations)
            material = origin["evidence"]
            physical = trial.excerpts(material, doc, lines)
            assert sorted(set(physical)) == [tuple(k) for k in p["literalSpans"]]
            assert p["neutralEvidence"] == trial.neutral_source(physical, doc, lines, len(grid) + 1)
            for alias, target in p["aliases"].items():
                key = host.arguments("open_table_citation", dict(citation=alias))["citation"]
                bound = registry[key]
                assert all(bound[k] == v for k, v in target.items())
                source = "\n\n".join(f"[{doc}:L{n}-L{n}]\n{lines[n - 1]}" for n in bound["lines"])
                assert study.qc.digest(source.encode()) == bound["reopenedSHA256"]
                assert target["revision"] == sub["sourceSHA256"]
            assert trial.neutral_answer("t999999", p["aliases"]) == "t999999"
            visible = trial.wire.visible_cells(material, doc, lines, grid, spans)
            receipts.append(
                dict(
                    id=qid,
                    arm=arm,
                    sourceTokens=p["sourceTokens"],
                    toolTokens=p["tokens"],
                    aliases=len(p["aliases"]),
                    empty=not material,
                    operands=operands <= visible,
                    operandsAndLabels=proof <= visible,
                )
            )
    groups = defaultdict(list)
    for rec in receipts:
        groups[rec["arm"]].append(rec)
    summary = {
        arm: dict(
            q=len(rs),
            operands=sum(r["operands"] for r in rs),
            withLabels=sum(r["operandsAndLabels"] for r in rs),
            empty=sum(r["empty"] for r in rs),
            missingMenu=sum(not r["aliases"] for r in rs),
            meanSourceTokens=mean(r["sourceTokens"] for r in rs),
            meanToolTokens=mean(r["toolTokens"] for r in rs),
        )
        for arm, rs in groups.items()
    }
    study.write_once(
        trial.OUT / "wire-source-audit.json",
        dict(
            freezeSHA256=study.filehash(trial.OUT / "freeze.json"),
            handleCount=len(registry),
            rows=receipts,
            summary=summary,
        ),
    )
    print(summary)


if __name__ == "__main__":
    verify()
