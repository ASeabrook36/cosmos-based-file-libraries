"""Run an isolated native worksheet session and display only source receipts explicitly cited."""

import argparse
import json
from pathlib import Path

import native_library_session as client
from ask_section_library import citation_check, delivered_packet
from run_native_depth import verify_trace

from fli_demo.worksheet_cell_receipts import MODES, CellReceiptServer

TEMPLATE = client.TEMPLATE
MODULE = "fli_demo.worksheet_cell_receipts"


def read_attempt(corpus, mode, model, question, folder):
    trace = verify_trace(folder, question, mode, model, TEMPLATE)
    packets = [p for c in trace["calls"] if (p := delivered_packet(c)) is not None]
    rendered, used, issue = CellReceiptServer(corpus, mode).resolve(trace["answer"], packets)
    return {
        **trace,
        "rawAnswer": trace["answer"],
        "answer": rendered,
        "usedReceipts": used,
        "citationIssue": issue or citation_check(rendered, trace["calls"]),
    }


def run(corpus, mode, model, question, folder):
    client.run(corpus, mode, model, question, folder, module=MODULE, modes=MODES)
    return read_attempt(corpus, mode, model, question, folder)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("question")
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--mode", choices=MODES, default="cell_receipts")
    p.add_argument("--model", choices=("gpt-6-luna", "gpt-6.2-sol"), default="gpt-6-luna")
    a = p.parse_args()
    t = run(a.corpus, a.mode, a.model, a.question, a.folder)
    print(json.dumps({k: t[k] for k in ("rawAnswer", "answer", "usedReceipts", "citationIssue")}, indent=2))
