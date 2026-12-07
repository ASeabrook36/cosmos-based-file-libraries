"""Replay the portable table reader on every qualifying source, question, and cap in both frozen populations."""

import argparse
import hashlib
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import numeric_table_opportunity as numeric
import study

from demo.library_transfer.eval.financial_table_service import VerifiedTableRows
from demo.library_transfer.public_panel.prepare import norm, order
from demo.library_transfer.reader import DenseEncoder


def replay(source):
    assert study.filehash(source) == numeric.SOURCE_SHA
    upstream = {s["table"]["uid"]: s for s in json.loads(source.read_bytes())}
    rows = []
    source_hashes = {}
    stages = ["typed-table-subtraction", "typed-table-percent"]
    with (
        tempfile.TemporaryDirectory(prefix="grid-transfer-parity-") as tmp,
        DenseEncoder("/private/tmp/library-typed-original-20261206.sqlite") as enc,
    ):
        base = Path(tmp)
        for stage in stages:
            folder = study.root_for(stage)
            assert study.filehash(folder / "view-answers.json") == study.read(folder / "view-lock.json")["viewsSHA256"]
            question = {v["id"]: v["question"] for v in study.read(folder / "questions.json")}
            tables = defaultdict(lambda: defaultdict(dict))
            for v in study.read(folder / "view-answers.json"):
                if v["arm"] in {"ranked_rows", "whole_else_raw"}:
                    tables[v["document"]][v["id"], v["cap"]][v["arm"]] = v
            for uid, cases in tables.items():
                table = upstream[uid]
                name = "finance-" + order("finance", uid)[:10] + ".md"
                _, _, grid = numeric.source_grid(table["table"]["table"])
                lines = ["# Financial statement " + uid[:8], *grid, *[norm(p["text"]) for p in table["paragraphs"]]]
                body = ("\n".join(lines) + "\n").encode()
                sha = hashlib.sha256(body).hexdigest()
                assert name not in source_hashes
                source_hashes[name] = sha
                (base / name).write_bytes(body)
                engine = SimpleNamespace(corpus=base, lines={name: lines}, digests={name: sha}, encoder=enc)
                reader = VerifiedTableRows.try_build(engine, name, allow_trailing_prose=True)
                try:
                    for (qid, cap), comparisons in sorted(cases.items()):
                        status = "unrecognized"
                        src_count = 0
                        if reader is not None:
                            key = "whole_else_raw" if reader.full_table_tokens <= cap else "ranked_rows"
                            expected = comparisons[key]
                            view = reader.packet(question[qid], cap, sha)
                            src_count = len(view["sources"])
                            if not src_count:
                                status = "declinedAtBudget"
                            elif view["text"] == expected["text"] and view["tokens"] == expected["tokens"]:
                                status = "exact"
                            else:
                                status = "different"
                            for s in view["sources"]:
                                assert s["source_sha256"] == sha and s["document"] == name
                                assert lines[s["start_line"] - 1][s["start_char"] : s["end_char"]] == s["text"]
                        rows.append(dict(stage=stage, document=name, id=qid, cap=cap, status=status, sources=src_count))
                finally:
                    if reader:
                        reader.close()
    assert len(rows) == 402 and len(source_hashes) == 105
    summary = dict(Counter(r["status"] for r in rows))
    out = study.root_for("native-financial-rows") / "mcp-table-transfer-parity.json"
    study.write_once(
        out,
        dict(
            upstreamSHA256=numeric.SOURCE_SHA,
            serviceSHA256=study.filehash(Path(__file__).with_name("financial_table_service.py")),
            designSHA256={s: study.filehash(study.root_for(s) / "view-lock.json") for s in stages},
            sourceSHA256=source_hashes,
            counts=summary,
            totalLiteralSourcePointers=sum(r["sources"] for r in rows),
            scope="Both previously qualified arithmetic populations. Known original table file, explicit grid scope.",
            rows=rows,
        ),
    )
    print(len(source_hashes), len(rows), summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path("/private/tmp/library-public-bench/tatqa.json"))
    replay(p.parse_args().source)
