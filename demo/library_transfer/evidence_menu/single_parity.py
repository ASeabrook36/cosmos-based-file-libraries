"""Verify the direct MCP search returns every deterministic ranked source packet over a real stdio connection."""

import argparse
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.eval.service_parity import searches


def replay(panels, cache):
    for p in panels:
        independent = p in ("u1", "u2")
        stage = study.root_for(("menu-transfer-" if independent else "menu-") + p)
        expected = study.read(stage / ("reader-packets.json" if independent else "rank-control-packets.json"))
        ref = {r["id"]: {"question": r["question"], "ranked": r["arms"]["ranked_with_notes"]} for r in expected}
        parent = study.root_for(p + "-base" if independent else p)
        corpus = study.ROOT / study.read(parent / "design.json")["fixture"] / "corpus"
        if independent:
            cat = study.root_for(p + "-catalogue-ingest")
        else:
            sha = study.read(stage / "menu-provenance.json")["catalogueSHA256"]
            cat = next(f.parent for f in study.RECORDS.glob("*ingest/records.json") if study.filehash(f) == sha)
        rows = searches(p, corpus, "ranked_ranges", ref, cache, "ranked", cat)
        study.write_once(
            stage / "single-return-mcp.json",
            {
                "scope": "Real MCP search_library, exact original evidence, "
                "rendered tokens and revision hashes, 900 token ceiling.",
                "queries": len(rows),
                "checks": rows,
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panels", nargs="+", choices=("primary", "unscoped", "u1", "u2"))
    p.add_argument("--cache", type=Path, required=True)
    a = p.parse_args()
    replay(a.panels, a.cache)
