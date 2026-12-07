"""Audit the public TableRAG data deposit against pinned upstream HybridQA, offline."""

import argparse
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[2]
RECORDS = ROOT / "records/library-transfer-20261206"
RELEASES = {
    "heteqa-tree.json": "456d42eb93629df65c9853ba4a514c43748310af",
    "hybridqa-release-tree.json": "db22fda8c5951438fade3c69d75b350335ba93b3",
    "hybridqa-source-tree.json": "dc066e1a6d5281511d8b73a6107d5ad2824cc2b2",
}


def load(path):
    return json.loads(path.read_bytes())


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def inventory(cache):
    trees = {}
    for filename, pin in RELEASES.items():
        tree = load(cache / filename)
        assert tree["sha"] == pin and not tree["truncated"]
        trees[filename] = {row["path"]: row["sha"] for row in tree["tree"]}
    main = load(cache / "heteqa-repo.json")
    assert main["commit"]["tree"]["sha"] == RELEASES["heteqa-tree.json"]
    paths = trees["heteqa-tree.json"]
    inputs = ["heteqa-official-questions.json", "heteqa-official.zip",
              "heteqa-official-docs.zip", "hybridqa-dev.json"]
    hashes = {name: hashlib.sha256((cache / name).read_bytes()).hexdigest() for name in inputs}
    assert git_blob((cache / inputs[1]).read_bytes()) == paths[
        "offline_data_ingestion_and_query_interface/dataset/hybridqa/dev_excel.zip"]
    assert git_blob((cache / inputs[3]).read_bytes()) == trees["hybridqa-release-tree.json"][
        "released_data/dev.traced.json"]
    upstream = {row["question_id"]: row for row in load(cache / inputs[3])}
    released = load(cache / inputs[0])
    ids = {item["question_id"] for item in released}
    assert len(ids) == len(released)
    fields = sorted(set.intersection(*(set(row) for row in released)))
    assert all(sorted(row) == fields for row in released)
    for item in released:
        origin = upstream[item["question_id"]]
        assert (item["question"], item["answer-text"]) == (origin["question"], origin["answer-text"])
    canonical_tables = {upstream[q]["table_id"] for q in ids}
    endpoints = Counter(",".join(sorted({n[3] for n in upstream[q]["answer-node"]})) or "none" for q in ids)
    markers = Counter()
    with ZipFile(cache / inputs[1]) as sheets, ZipFile(cache / inputs[2]) as docs:
        workbooks = {Path(n).stem for n in sheets.namelist() if n.startswith("dev_excel/") and n.endswith(".xlsx")}
        docsets = {Path(n).stem for n in docs.namelist() if n.startswith("dev_doc/") and n.endswith(".json")}
        assert workbooks == docsets and canonical_tables <= workbooks
        tables = {}
        for name in sorted(canonical_tables):
            raw = docs.read(f"dev_doc/{name}.json")
            assert git_blob(raw) == trees["hybridqa-source-tree.json"][f"request_tok/{name}.json"]
            with io.BytesIO(sheets.read(f"dev_excel/{name}.xlsx")) as stream:
                wb = load_workbook(stream, read_only=True, data_only=False)
                try:
                    assert len(wb.worksheets) == 1
                    grid = list(wb.active.values)
                finally:
                    wb.close()
            tables[name] = grid, set(json.loads(raw))
        for q in ids:
            item = upstream[q]
            grid, destinations = tables[item["table_id"]]
            for label, (row, col), uri, kind in item["answer-node"]:
                markers["nodes"] += 1
                has_cell = 0 <= row < len(grid) - 1 and 0 <= col < len(grid[row + 1])
                if has_cell:
                    markers["cellAddressExists"] += 1
                    value = grid[row + 1][col]
                    markers["cellLabelEqualsNodeLabel"] += str(value) == label
                if kind == "passage":
                    markers["passageNodes"] += 1
                    markers["passageUriInOriginalDocMap"] += uri in destinations
    prior = load(RECORDS / "linked-tables/selection.json")
    overlap = {}
    for panel, group in prior["groups"].items():
        overlap[panel] = {
            "screened": len(group),
            "tablesInFullArchive": sum(row["table"] in workbooks for row in group),
            "tablesWithDepositQuestion": sum(row["table"] in canonical_tables for row in group),
            "questionsInDeposit": sum(row["id"] in ids for row in group),
            "nativeReserve": len(prior["reserve"][panel]),
            "nativeQuestionsInDeposit": len(set(prior["reserve"][panel]) & ids),
        }
    return {
        "TableRAGCommit": main["sha"], "trees": RELEASES, "inputSHA256": hashes,
        "questionsExactlyMatchingUpstreamIdWordingAndAnswer": len(ids),
        "upstreamDevQuestions": len(upstream), "fieldsInEveryDepositedQuestion": fields,
        "canonicalSourceTables": len(canonical_tables), "xlsAndDocPairsInArchive": len(workbooks),
        "depositedTableIdRequiresUpstreamJoin": sum(r["table_id"] != upstream[r["question_id"]]["table_id"]
                                                    for r in released),
        "canonicalDocumentSetsMatchingUpstreamGitBlob": len(canonical_tables),
        "upstreamAnswerNodeTypeSets": dict(sorted(endpoints.items())),
        "upstreamAnswerNodePointers": dict(markers),
        "priorHybridQALinkedTablePanels": overlap,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("/private/tmp/library-public-bench"))
    args = parser.parse_args()
    print(json.dumps(inventory(args.cache), indent=2, sort_keys=True))
