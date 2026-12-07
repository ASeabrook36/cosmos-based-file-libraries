"""Grade ordinary Office line citations opening with or without physical headers using the same answers."""

import argparse
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import trial

from demo.row_header_trial import grade as engine
from demo.table_citation_lab.native import grade, prepare
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer
from fli_demo.native_table_line_open import NativeTableLineOpener


def cases():
    full, _, original = grade.cases()
    packets = {(r["id"], r["arm"]): r for r in prepare.read(prepare.RECORD / "packets.json")}
    groups = defaultdict(set)
    lookup, evaluated, openings = {}, {}, []
    with tempfile.TemporaryDirectory() as tmp:
        orig = prepare.HERE / "originals"
        tree = Path(tmp) / "index"
        build(orig, tree)
        server = NativeTableCitationServer(tree / "corpus", orig, library_id=prepare.LIB)
        try:
            opener = NativeTableLineOpener(server)
            for (tier, qid, arm), (uid, _, _) in original.items():
                if arm != "current":
                    continue
                case = full[uid]
                p = packets[qid, arm]
                docs = []
                for s in p["sources"]:
                    row = server.owners[s["document"], s["start_line"]].evidence(s["start_line"], s["end_line"])
                    assert all(row[k] == v for k, v in s.items())
                    docs.append(row)
                answer = case["candidateAnswer"]
                binding = opener.bind(answer, docs)
                chunks, receipts = [], []
                last = 0
                for link in binding["links"]:
                    rows = opener.open(link)
                    headers = [s["citation"] for s in rows[0]["sources"][:-1]]
                    assert headers and all([s["citation"] for s in row["sources"][:-1]] == headers for row in rows)
                    chunks.append(answer[last : link["end"]] + " [column headers: " + ", ".join(headers) + "]")
                    receipts.append(
                        dict(
                            reference=link["reference"],
                            targets=link["targets"],
                            headers=headers,
                            file=rows[0]["native"]["file"],
                            revision=rows[0]["native"]["sha256"],
                        )
                    )
                    last = link["end"]
                chunks.append(answer[last:])
                openings.append(dict(tier=tier, id=qid, openings=receipts))
                for condition, candidate in (("literal", answer), ("with_headers", "".join(chunks))):
                    payload = {k: v for k, v in case.items() if k != "caseId"}
                    payload["candidateAnswer"] = candidate
                    key = engine.prior.idhash(payload)[:16]
                    evaluated[key] = dict(caseId=key, **payload)
                    groups[qid].add(key)
                    lookup[tier, qid, condition] = (key, [], [])
        finally:
            server.close()
    return evaluated, groups, lookup, openings


def main():
    argparse.ArgumentParser(add_help=False).parse_known_args()
    out = trial.OUT / "line-open/native"
    out.mkdir(parents=True, exist_ok=True)
    evaluated, groups, lookup, openings = cases()
    if "--run" in sys.argv:
        prepare.save(out / "openings.json", openings)
    else:
        assert openings == prepare.read(out / "openings.json")
    engine.load_cases = lambda: (evaluated, groups, lookup)
    engine.RULES = prepare.read(prepare.RECORD / "reviews.json")["gradeRules"]
    engine.RECORD = out
    engine.run_answers.ARMS = ("literal", "with_headers")
    sys.argv.extend(["--work", str(trial.WORK / "line-open-native")])
    engine.main()


if __name__ == "__main__":
    main()
