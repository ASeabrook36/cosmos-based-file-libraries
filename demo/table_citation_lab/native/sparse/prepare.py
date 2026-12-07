"""Replay or seal a literal-anchored four-label search versus the original dense native row labels."""

import argparse
import tempfile
from pathlib import Path

from demo.table_citation_lab.native import prepare as prior
from fli_demo.native_table_citations_mcp import NativeTableCitationServer
from fli_demo.native_table_citations_sparse import MAX_LABELS, SparseNativeTableCitationServer

HERE = Path(__file__).resolve().parent
RECORD = prior.RECORD / "sparse"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    opt = cli.parse_args()
    for name, checksum in prior.read(RECORD / "freeze.json").items():
        assert prior.sha((prior.ROOT / name).read_bytes()) == checksum, f"Frozen artifact changed: {name}"
    outputs = {}
    with tempfile.TemporaryDirectory() as tmp:
        for arm, reader in [("dense", NativeTableCitationServer), ("sparse", SparseNativeTableCitationServer)]:
            outputs[arm] = prior.collect(Path(tmp) / arm, fixture=HERE, reader=reader, library_id="native-sparse-2026")
    rows, audits = [], []
    baseline = {}
    for arm, data in outputs.items():
        for packet in data["packets.json"]:
            qid = packet["id"]
            if packet["arm"] == "current":
                assert baseline.setdefault(qid, packet) == packet
            else:
                rows.append({**packet, "arm": arm})
        group = data["packet-audit.json"]
        for a in group["queries"]:
            if arm == "sparse":
                assert a["opened"] <= MAX_LABELS
            audits.append({**a, "arm": arm})
    inventory = {"verifiedRows": group["verifiedRows"], "queries": audits}
    for filename, value in [("packets.json", rows), ("packet-audit.json", inventory)]:
        path = RECORD / filename
        if opt.verify or path.exists():
            assert prior.read(path) == value
        else:
            prior.save(path, value)
    print(len(rows), "paired packets audited")


if __name__ == "__main__":
    main()
