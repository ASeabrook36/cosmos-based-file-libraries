"""Verify the compact table route and its reopened citations through a real local MCP process."""

import argparse
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.eval.service_parity import client, expected_documents


def verify(cache, output):
    out = study.root_for("native-financial-rows")
    design, rows = study.verify_seal(out)
    policy = study.read(out / "source-routing-plan.json")
    assert policy["freezeSHA256"] == study.filehash(out / "freeze.json")
    corpus = study.ROOT / design["fixture"] / "corpus"
    results = []
    with client(corpus, "source_context", cache) as call:
        for qid, row in rows.items():
            reference = row[policy["plans"][qid]["route"]]
            docs = expected_documents(reference)
            assert len(docs) == 1
            doc = docs[0]["document"]
            args = {"query": row["question"], "document": doc, "max_tokens": 160}
            normal = call("search_library", args)["structuredContent"]
            assert normal["readingStrategy"] == "nearby"
            reply = call("search_table_rows", args)["structuredContent"]
            assert reply["readingStrategy"] == "table_rows" and reply["documents"] == docs
            assert reply["evidence"] == reference["text"] and reply["evidenceTokens"] == reference["tokens"] <= 160
            original = (corpus / doc).read_text().splitlines()
            reopened = []
            for item in reply["tableCitations"]:
                source = call("open_table_citation", {"citation": item["citation"]})["structuredContent"]
                lines = [*item.get("headerLines", [item["headerLine"]]), item["rowLine"]]
                exact = "\n\n".join(f"[{doc}:L{n}-L{n}]\n{original[n - 1]}" for n in lines)
                assert source["evidence"] == exact and source["documents"] == docs
                reopened.append({"citation": item["citation"], "originalLines": lines})
            assert reopened
            results.append(
                {
                    "question": qid,
                    "document": docs[0],
                    "sourceTokens": reply["evidenceTokens"],
                    "evidenceSHA256": study.qc.digest(reply["evidence"].encode()),
                    "reopened": reopened,
                }
            )
    study.write_once(
        output,
        {
            "sealedPackets": policy["freezeSHA256"],
            "implementation": {
                name: study.filehash(study.TRIAL / name)
                for name in ("service.py", "citations.py", "eval/financial_table_service.py")
            },
            "questions": results,
        },
    )
    print(
        len(results), "compact openings and", sum(len(r["reopened"]) for r in results), "original citations verified."
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    verify(args.cache, args.out)
