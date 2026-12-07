"""Reconcile a completed local projection soak receipt with two reopened, read-only SQLite databases."""

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path

from audit_prose_results import ROOT, sha


def hash_bytes(value):
    return hashlib.sha256(value).hexdigest()


def final_store(path, expected_docs):
    # Immutable mode reads a closed writer's checkpointed main database without even creating a -shm file.
    assert not Path(str(path) + "-wal").exists() or Path(str(path) + "-wal").stat().st_size == 0
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        db.row_factory = sqlite3.Row
        (lib,) = db.execute("SELECT * FROM library").fetchall()
        name = lib["id"]
        assert name == lib["bound"] and (lib["status"], lib["kind"]) == ("ready", "personal")
        assert path.stem == hash_bytes(name.encode())
        statuses, replacement, text_by_doc, spans, node_paths = Counter(), 0, {}, {}, {}
        for r in db.execute("SELECT * FROM document"):
            status = r["status"]
            statuses[status] += 1
            assert status == "ready" and r["generation"] == r["activeGeneration"] >= 1
            replacement += r["generation"] - 1
            assert hash_bytes(r["body"]) == r["digest"] and hash_bytes(r["artifact"].encode()) == r["artifactDigest"]
            lines = r["body"].decode().splitlines(keepends=True)
            assert name in lines[0] and re.search(rf"\b[Ee]dition {r['generation']}\.", lines[1])
            doc = r["id"]
            assert r["name"] == doc + ".md"
            text_by_doc[doc] = lines
            node_paths[doc, "n0"] = (r["name"],)
            artifact = json.loads(r["artifact"])
            for node, parent, title, lo, hi in artifact["nodes"]:
                assert (doc, node) not in spans and 1 <= lo <= hi <= len(lines)
                spans[doc, node] = lo, hi
                assert re.fullmatch(r"#{1,6} " + re.escape(title), lines[lo - 1].rstrip("\n"))
                node_paths[doc, node] = (*node_paths[doc, parent], title)
        assert statuses == {"ready": expected_docs}
        live_passages = db.execute("SELECT count(*) FROM passage").fetchone()[0]
        assert live_passages == db.execute("SELECT count(*) FROM passage_index").fetchone()[0]
        joins = 0
        for r in db.execute(
            "SELECT p.doc,p.node,p.lo,p.hi,f.path,f.body FROM passage p JOIN passage_index f ON f.rowid=p.rowid"
        ):
            doc, node, lo, hi, printed_path, content = r
            start, end = spans[doc, node]
            assert start <= lo <= hi <= end and "".join(text_by_doc[doc][lo - 1 : hi]) == content
            assert " / ".join(node_paths[doc, node]) == printed_path
            joins += 1
        assert live_passages == joins
        return {
            "documents": expected_docs,
            "verifiedNativeBodyDigests": len(text_by_doc),
            "verifiedStructureArtifactDigests": len(text_by_doc),
            "verifiedPassageTextsAndHeadingPaths": joins,
            "verifiedSectionSpans": len(spans),
            "activeLibraryRevision": lib["revision"],
            "persistedDocumentReplacements": replacement,
        }


def reconstruct(record, storage):
    claimed = json.loads(record.read_bytes())
    assert claimed["state"] == "completed" and claimed["azureSpendUSD"] == 0
    started = datetime.fromisoformat(claimed["startedUTC"])
    stopped = datetime.fromisoformat(claimed["observedUTC"])
    assert abs((stopped - started).total_seconds() - claimed["elapsedSeconds"]) < 1
    assert 0 <= claimed["elapsedSeconds"] - claimed["requestedSeconds"] < 120
    for name, digest in claimed["implementation"].items():
        path = ROOT / ("demo/source_context" if name == "soak_projection.py" else "src/fli_demo") / name
        assert sha(path) == digest
    counts = claimed["counts"]
    all_searches = counts["coldSearch"] + counts["warmSearch"]
    assert all_searches == counts["exactRead"] + counts["concurrentRevisionFences"]
    assert counts["freshConnections"] == counts["coldSearch"]
    assert counts["crossLibraryFences"] == counts["personalLibraryFences"]
    assert counts["publication"] == counts["idempotentPublishes"] >= counts["retiredHandleFences"]
    assert 0 < counts["sourceRanges"] - counts["contextRanges"] <= all_searches * 3
    files = sorted(storage.glob("*.sqlite3"))
    result = [final_store(f, claimed["documentsPerLibrary"]) for f in files]
    assert len(result) == claimed["libraries"] == 2
    replacements = sum(d["persistedDocumentReplacements"] for d in result)
    assert replacements == counts["publication"]
    revisions = sum(d["activeLibraryRevision"] for d in result)
    assert revisions == replacements + counts["retirements"] + sum(d["documents"] for d in result)
    return {
        "soakSHA256": sha(record),
        "elapsedSeconds": claimed["elapsedSeconds"],
        "checkedLibraryStores": result,
        "searches": all_searches,
        "successfulExactReads": counts["exactRead"],
        "interleavedReadRevisionChanges": counts["concurrentRevisionFences"],
        "sourceRanges": counts["sourceRanges"],
        "contextRangesIncludedInSourceRanges": counts["contextRanges"],
        "totalReplacementsRecoveredFromPersistedGenerations": replacements,
        "libraryRevisionsReconciledAcrossInitialCreatesReplacementsAndRetirements": revisions,
        "modelCalls": 0,
        "azureRequests": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, required=True)
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.write_text(json.dumps(reconstruct(args.record, args.store), indent=2) + "\n")
