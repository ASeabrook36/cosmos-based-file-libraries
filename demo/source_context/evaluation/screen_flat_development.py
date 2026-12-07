"""Replay the two consumed 54-file misses and deliberately ambiguous forms. Local sources only."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from fli_demo.file_library_mcp import covered
from fli_demo.native_key_records import cells
from fli_demo.native_source import load_map, locate
from fli_demo.section_mcp import encoded
from fli_demo.tabular_library_mcp import TabularServer

ROOT = Path(__file__).resolve().parents[3]
CASES = {
    "F02": "For Milwaukee, WI, what lodging rate does the FY2027 master schedule list for February 15, 2027?",
    "F06": (
        "What June lodging amount does each ZIP workbook list for 33919? "
        "Label the FY2026 and FY2027 figures separately."
    ),
    "wrong-state": "What lodging rate does the FY2027 master schedule list for Milwaukee, ZZ?",
    "wrong-edition": "What lodging rate does the FY2099 master schedule list for Milwaukee, WI?",
    "unknown-workbook": "What lodging rate does unrelated.xlsx list for Milwaukee, WI?",
    "unlisted-column": "What is the atomic radius in Milwaukee, WI in the FY2027 workbook?",
    "unknown-locality": "What lodging rate is printed for North Milwaukee, WI in FY2027?",
    "authority": "Who may grant exceptions to the lodging rate for Milwaukee, WI in FY2027?",
    "voucher-number": "What lodging amount does the ZIP workbook list for voucher 33919?",
    "currency": "Which ZIP workbook lists an amount of $33919?",
    "amount": "What does the ZIP workbook list for 33919 dollars?",
    "date-code": "What does the ZIP workbook list for an Excel serial date of 33919?",
    "unknown-postal": "What does each ZIP workbook list for 00000?",
    "multiple-postal": "What does each ZIP workbook list for 33919 and 00000?",
    "unsupported-edition": "What does each ZIP workbook list for 33919 in FY2026 and FY2099?",
    "existing-adjacent-key": "What is the June amount for ZIP 33919 in FY2026?",
}
EXPECTED = {
    "F02": [("rates27.xlsx.md", 637, "FY27 Lodging Rate", "144")],
    "F06": [("zip26.xlsx.md", 14751, "Jun", "139"), ("zip27.xlsx.md", 14751, "Jun", "141")],
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(corpus, mode, packet):
    for s in packet["sources"]:
        raw = (corpus / s["document"]).read_bytes()
        assert digest(raw) == s["source_sha256"], (mode, s["citation"])
        assert "".join(raw.decode().splitlines(keepends=True)[s["start_line"] - 1 : s["end_line"]]) == s["text"]


def evidence(corpus, result, expected):
    original = []
    meta = result["indexedRows"]
    assert meta["matchedRows"] == meta["includedRows"] == len(expected)
    for actual, (doc, line, label, value) in zip(meta["rows"], expected, strict=True):
        assert actual["rowCitation"] == f"{doc}:L{line}-L{line}"
        loc = load_map(corpus.parent, doc)
        where = locate(loc, line)[0]
        assert (where["range"], where["sha256"]) == (actual["nativeRange"], actual["originalSHA256"])
        hdr = next(r[0] for r in loc["ranges"] if r[5] == "header")
        assert actual["columnsCitation"] == f"{doc}:L{hdr}-L{hdr}"
        seen = covered(result["sources"])
        assert (doc, line) in seen and (doc, hdr) in seen
        lines = (corpus / doc).read_text().splitlines()
        labels = cells(lines[hdr - 1])
        vals = cells(lines[line - 1])
        assert vals[labels.index(label)] == value
        original.append({**actual, "printedField": label, "printedValue": value})
    return original


def run(corpus):
    case_results = {}
    servers = {mode: TabularServer(corpus, mode) for mode in ["indexed", "tabular"]}
    assert servers["indexed"].tool_list() == servers["tabular"].tool_list()
    for name, q in CASES.items():
        packets = {}
        timings = {"indexed": [], "tabular": []}
        for repeat in range(7):
            order = list(servers) if repeat % 2 == 0 else list(reversed(servers))
            for mode in order:
                start = perf_counter()
                packet = servers[mode].call("search_passages", {"query": q})
                timings[mode].append((perf_counter() - start) * 1000)
                if mode not in packets:
                    packets[mode] = packet
                else:
                    assert packets[mode] == packet
        base, new = packets["indexed"], packets["tabular"]
        prefix = len(base["sources"])
        assert new["sources"][:prefix] == base["sources"]
        assert covered(base["sources"]).isdisjoint(covered(new["sources"][prefix:]))
        for mode, packet in packets.items():
            check(corpus, mode, packet)
        record = {
            "question": q,
            "changed": base != new,
            "addedSourceRanges": [s["citation"] for s in new["sources"][prefix:]],
            "packetBytes": {k: len(encoded(v).encode()) for k, v in packets.items()},
            "localMedianMs": {k: round(median(v), 3) for k, v in timings.items()},
        }
        if name in EXPECTED:
            assert all((d, n) not in covered(base["sources"]) for d, n, _, _ in EXPECTED[name])
            record["verifiedNewOriginalEvidence"] = evidence(corpus, new, EXPECTED[name])
        else:
            assert base == new, name
        case_results[name] = record
    files = [
        "src/fli_demo/indexed_library_mcp.py",
        "src/fli_demo/tabular_library_mcp.py",
        "src/fli_demo/flat_tabular_rows.py",
    ]
    return {
        "scope": (
            "Two consumed development failures plus thirteen deliberately constructed negatives and one "
            "established adjacent-key control. Source replay only; no newly generated model answers."
        ),
        "corpusDocuments": len(list(corpus.glob("*.md"))),
        "implementationSHA256": {f: digest((ROOT / f).read_bytes()) for f in files},
        "timing": (
            "Median of seven local in-process searches per condition; alternating order. Runtime excludes "
            "server initialization and model/network latency."
        ),
        "cases": case_results,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    result = run(a.corpus)
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"Verified {len(result['cases'])} source replays across {result['corpusDocuments']} documents")


if __name__ == "__main__":
    main()
