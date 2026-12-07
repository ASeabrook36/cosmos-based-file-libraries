"""Replay official two-source question openings through the public MCP server over stdio."""
import argparse
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.eval.service_parity import client, expected_documents, searches


def run(cache):
    result = []
    for name in ["hotpot-a","hotpot-b"]:
        d, rows = study.verify_seal(study.root_for(name))
        corpus = study.ROOT / d["fixture"] / "corpus"
        for arm in ("linked","named"):
            result.extend(searches(name,corpus,arm,rows,cache))
        with client(corpus,"linked",cache) as call:
            row = next(iter(rows.values()))
            doc = expected_documents(row["linked"])[0]["document"]
            view = call("search_library",{"query":row["question"],"document":doc,"max_tokens":190})["structuredContent"]
            assert {d["document"] for d in view["documents"]}=={doc} and 0<view["evidenceTokens"]<=190
            assert call("search_library",{"query":row["question"],"document":"missing.md"})["isError"]
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    rows=run(a.cache)
    study.write_once(a.out,dict(implementation=study.filehash(study.TRIAL/"service.py"),requests=len(rows),rows=rows))
