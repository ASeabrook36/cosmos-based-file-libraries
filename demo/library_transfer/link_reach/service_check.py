"""Check the selective live MCP response against separately computed routes and sealed evidence."""

import argparse
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.eval.service_parity import client, expected_documents


def run(cache, output, strategy="linked_when_named"):
    checks = []
    for panel, stage in (
        ("hotpot-a", "hotpot-a"),
        ("hotpot-b", "hotpot-b"),
        ("mixed", "primary"),
        ("authored", "unscoped"),
        ("named-c", "external-c-scoped"),
        ("u1", "u1-base"),
        ("u2", "u2-base"),
    ):
        design, rows = study.verify_seal(study.root_for(stage))
        corpus = study.ROOT / design["fixture"] / "corpus"
        choices = study.read(study.RECORDS / "link-reach" / (panel + ".json"))["choices"]
        assert set(rows) == set(choices)
        activations = {}
        if panel in {"u1", "u2"}:
            _, activations = study.verify_seal(study.root_for("link-eligible-" + panel))
        with client(corpus, strategy, cache) as call:
            for qid, row in rows.items():
                route = choices[qid]["route"]
                expected = row[route] if route in row else activations[qid][route]
                result = call("search_library", {"query": row["question"]})["structuredContent"]
                assert result["readingStrategy"] == route
                assert result["evidence"] == expected["text"] and result["evidenceTokens"] == expected["tokens"]
                assert result["documents"] == expected_documents(expected)
                checks.append(
                    dict(panel=panel, id=qid, route=route, evidenceSHA256=study.qc.digest(expected["text"].encode()))
                )
            if panel.startswith("hotpot"):
                named = next(rows[k]["question"] for k, v in choices.items() if v["route"] == "linked")
                plain = next(rows[k]["question"] for k, v in choices.items() if v["route"] == "nearby")
                for original, q, expected in ((named, plain, "linked"), (plain, named, "nearby")):
                    response = call("search_library", {"original_query": original, "query": q})["structuredContent"]
                    assert response["readingStrategy"] == expected
                doc = next(iter(result["documents"]))["document"]
                scoped = call("search_library", {"original_query": named, "query": plain, "document": doc})[
                    "structuredContent"
                ]
                assert scoped["readingStrategy"] == "nearby"
                assert {v["document"] for v in scoped["documents"]} == {doc}
        print(panel, len(rows), flush=True)
    study.write_once(
        output,
        dict(
            serviceSHA256=study.filehash(study.TRIAL / "service.py"),
            gateSHA256=study.filehash(Path(__file__).with_name("gate.py")),
            checks=checks,
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--strategy", choices=["linked_when_named", "source_context"], default="linked_when_named")
    for key in ("cache", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    opts = cli.parse_args()
    run(opts.cache, opts.out, opts.strategy)
