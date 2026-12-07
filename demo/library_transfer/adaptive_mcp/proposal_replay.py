"""Show two different source-backed reads inside the original first-principles proposal."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.version_mcp.example_files import EXAMPLE

from .replay import client

CONSULTS = study.ROOT / "docs/consults"
PROPOSAL = "2026-10-28-document-understanding-proposal.md"
COMPANIONS = ("2026-10-28-document-understanding-research.md", "2026-10-29-modular-ingestion-assessment.md")
TABLE_QUESTION = (
    "How many entries are in the format adapters and genre profiles table "
    "with first useful behavior and quality boundary?"
)
PROSE_QUESTION = "How is concurrent rebuilding of the library contents overview handled?"


def run(save=None):
    with tempfile.TemporaryDirectory(prefix="library-proposal-regions-") as temp:
        root = Path(temp) / "library"
        shutil.copytree(EXAMPLE / "originals", root)
        for name in (PROPOSAL, *COMPANIONS):
            shutil.copy2(CONSULTS / name, root / name)
        original = (root / PROPOSAL).read_text().splitlines()
        with client(root) as rpc:
            found = rpc.call("search_library", query=TABLE_QUESTION, max_tokens=900)
            rank, table_hit, table = next(
                (i, hit, table)
                for i, hit in enumerate(found["hits"], 1)
                for table in hit.get("tableCalculations", [])
                if "Quality boundary" in table["columns"]
            )
            verified = rpc.call(
                table["tool"], table=table["table"], revision=table["revision"], expression={"op": "countRows"}
            )
            proofs = rpc.call("open_calculation", receipt=verified["receipt"], limit=32)
            assert proofs["nextOffset"] is None
            observed = [e for e in proofs["events"] if e["kind"] == "row"]
            first = next(i for i, line in enumerate(original) if line.startswith("| Adapter/profile |"))
            data = []
            for line in original[first + 2 :]:
                if not line.startswith("|"):
                    break
                data.append(line.split("|")[1].strip())
            assert len(observed) == len(data) == table["dataRows"] == int(verified["value"][0])
            assert all(e["matched"] for e in observed)

            found = rpc.call("search_library", query=PROSE_QUESTION, max_tokens=900)
            prose_rank, prose_hit, section = next(
                (i, h, o)
                for i, h in enumerate(found["hits"], 1)
                for o in h["offers"]
                if o.get("heading") == "Library overview lifecycle"
            )
            assert "tableCalculations" not in prose_hit
            opening = rpc.call(
                "open_evidence",
                document=prose_hit["document"],
                revision=found["revisions"][prose_hit["document"]],
                handle=section["handle"],
                anchor_line=section["anchorLine"],
                max_tokens=900,
            )
            # Independently reopen every displayed line from the original proposal.
            for first_line, last_line in opening["ranges"]:
                assert "\n".join(original[first_line - 1 : last_line]) in opening["evidence"]
            assert "Coalesce a burst of uploads into one rebuild." in opening["evidence"]
            assert table_hit["original"] == prose_hit["original"] == opening["original"]
            assert opening["original"]["file"] == PROPOSAL
            result = dict(
                kind=(
                    "Scripted local MCP replay of two unscoped searches. "
                    "The script chooses a displayed column or heading."
                ),
                sources=sum(f.is_file() for f in root.rglob("*")),
                original=opening["original"],
                table=dict(
                    question=TABLE_QUESTION,
                    rank=rank,
                    hitLines=[table_hit["startLine"], table_hit["endLine"]],
                    source=table["source"],
                    columns=table["columns"],
                    profiles=data,
                    countAlreadyOnHit=table["dataRows"],
                    countFromOperation=verified["value"],
                    checkedRows=len(observed),
                    receipt=verified["receipt"],
                ),
                prose=dict(
                    question=PROSE_QUESTION,
                    rank=prose_rank,
                    hitLines=[prose_hit["startLine"], prose_hit["endLine"]],
                    heading=section["heading"],
                    offered=[o["kind"] for o in prose_hit["offers"]],
                    openedRanges=opening["ranges"],
                    evidence=opening["evidence"],
                ),
            )
        if save is not None:
            study.write_once(save, result)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--save", type=Path)
    run(cli.parse_args().save)
