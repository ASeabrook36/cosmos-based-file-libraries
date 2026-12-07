import copy
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from fli_demo.compact_table_citations_mcp import CompactRowServer
from fli_demo.table_evidence_archive import TableEvidenceArchive

TABLE = """# Field records

| Station | March | July |
| --- | --- | --- |
| Pine Marsh | 3 | 11 |
| Hazel Bend | 14 | 7 |

## Second survey

| Station | July | March |
| --- | --- | --- |
| Pine Marsh | 3 | 11 |
"""


@pytest.fixture
def corpus(tmp_path):
    p = tmp_path / "corpus"
    p.mkdir()
    (p / "field.md").write_text(TABLE)
    return p


def answer(reader, question="Pine Marsh"):
    search = reader.call("search_passages", {"query": question})
    rows = search["rowCitations"]["field.md"]
    a, b = rows["5"], rows["12"]
    return a, b, reader.bind_answer(f"March counts are 3 [{a}] and 11 [{b}].")


def close(reader):
    reader.library.db.close()
    if reader.grid:
        reader.grid.db.close()


@pytest.mark.parametrize(("layout", "count"), [("shared", 4), ("inline", 3)])
def test_point_read_reopening_retries_and_archive_size(corpus, tmp_path, layout, count):
    path = tmp_path / "saved.db"
    reader = CompactRowServer(corpus, library_id="lake")
    a, b, bound = answer(reader)
    with TableEvidenceArchive(path, "lake", layout=layout) as store:
        aid = store.save(reader, bound)
        before = store.inventory()
        assert store.save(reader, bound) == aid and before == store.inventory()
        assert before["row"]["items"] == 2 and before["answer"]["items"] == 1 and before["revision"]["items"] == 1
        assert before.get("header", {}).get("items", 0) == (2 if layout == "shared" else 0)
    close(reader)
    # The answer opens after the entire local original folder is gone.
    (corpus / "field.md").unlink()
    with TableEvidenceArchive(path, "lake", layout=layout) as store:
        assert store.open_answer(aid) == bound and store.last_reads == {"answer": 1, "revision": 1}
        for alias, expected in ((a, [3, 5]), (b, [10, 12])):
            opened = store.open(answer_id=aid, citation=f"[{alias}]")
            assert [v["start_line"] for v in opened["sources"]] == expected
            assert sum(store.last_reads.values()) == count and store.last_reads["revision"] == 1
            direct = store.open(citation=bound["citations"][alias])
            assert direct == opened and sum(store.last_reads.values()) == count - 1
    with pytest.raises(ValueError, match="layout"):
        TableEvidenceArchive(path, "lake", layout="inline" if layout == "shared" else "shared")


def test_old_source_and_new_revision_do_not_cross(corpus, tmp_path):
    reader = CompactRowServer(corpus, library_id="lake")
    alias, _, bound = answer(reader)
    old = reader.call("open_row_citation", {"citation": bound["citations"][alias]})
    path = tmp_path / "saved.db"
    with TableEvidenceArchive(path, "lake") as archive:
        first = archive.save(reader, bound)
        (corpus / "field.md").write_text(TABLE.replace("March", "April").replace("| 3 | 11 |", "| 3 | 99 |"))
        updated = CompactRowServer(corpus, library_id="lake")
        newalias, _, newbound = answer(updated)
        with pytest.raises(ValueError, match="document revision"):
            archive.save(updated, bound)
        second = archive.save(updated, newbound)
        assert first != second
        assert archive.open(answer_id=first, citation=alias) == old
        assert "April" in archive.open(answer_id=second, citation=newalias)["sources"][0]["text"]
        assert "99" in archive.open(answer_id=second, citation=newalias)["sources"][1]["text"]
        archive.set_revision_access(bound["citations"][alias], allowed=False)
        for get in (
            lambda: archive.open_answer(first),
            lambda: archive.open(answer_id=first, citation=alias),
            lambda: archive.open(citation=bound["citations"][alias]),
            lambda: archive.save(reader, bound),
        ):
            with pytest.raises(PermissionError):
                get()
        assert archive.open_answer(second) == newbound
        archive.set_revision_access(bound["citations"][alias], allowed=True)
        assert archive.open(answer_id=first, citation=alias) == old
    close(updated)
    close(reader)


def test_trusted_partition_and_live_policy(corpus, tmp_path):
    (corpus / "other.md").write_text(TABLE.replace("Pine Marsh", "Quartz Ridge"))
    reader = CompactRowServer(corpus, library_id="lake")
    alias, _, bound = answer(reader)
    search = reader.call("search_passages", {"query": "Quartz Ridge"})
    other = search["rowCitations"]["other.md"]["5"]
    bound = reader.bind_answer(f"Two sites: [{alias}] and [{other}].")
    allowed = {"field.md", "other.md"}

    def permit(library, doc, revision):
        return library == "lake" and doc in allowed

    path = tmp_path / "saved.db"
    with TableEvidenceArchive(path, "lake", allow_revision=permit) as store:
        aid = store.save(reader, bound)
        allowed.remove("other.md")
        with pytest.raises(PermissionError):
            store.open_answer(aid)
        with pytest.raises(PermissionError):
            store.open(answer_id=aid, citation=other)
        assert store.last_reads == {"answer": 1, "revision": 1}
        result = store.open(answer_id=aid, citation=alias)
        assert {s["document"] for s in result["sources"]} == {"field.md"}
    with TableEvidenceArchive(path, "other-library") as neighbor:
        assert neighbor.inventory() == {}
        with pytest.raises(KeyError):
            neighbor.open_answer(aid)
        with pytest.raises(KeyError):
            neighbor.open(citation=bound["citations"][alias])
        with pytest.raises(ValueError, match="trusted archive"):
            neighbor.save(reader, bound)
    close(reader)


def test_rollback_at_publish_retry_and_integrity_errors(corpus, tmp_path, monkeypatch):
    reader = CompactRowServer(corpus, library_id="lake")
    alias, _, bound = answer(reader)
    with TableEvidenceArchive(tmp_path / "saved.db", "lake") as store:
        put = store._put

        def fail_publish(key, kind, body, **kwargs):
            if kind == "answer":
                raise RuntimeError("Simulated publish interruption")
            return put(key, kind, body, **kwargs)

        with monkeypatch.context() as m:
            m.setattr(store, "_put", fail_publish)
            with pytest.raises(RuntimeError):
                store.save(reader, bound)
        assert store.inventory() == {}
        aid = store.save(reader, bound)
        with pytest.raises(ValueError, match="Invalid answer"):
            store.save(reader, reader.bind_answer(f"Unissued and issued [{alias}, R999]."))
        with pytest.raises(ValueError, match="every citation group"):
            store.save(reader, reader.bind_answer(f"Mixed records [{alias}, field.md:L3]."))
        changed = copy.deepcopy(bound)
        changed["answer"] += " wrong"
        with pytest.raises(ValueError, match="Invalid answer"):
            store.save(reader, changed)
        with pytest.raises(ValueError, match="does not belong"):
            store.open(answer_id=aid, citation="R987")
        store.db.execute("UPDATE archive_item SET body=? WHERE id=?", (b"changed", bound["citations"][alias]))
        with pytest.raises(ValueError, match="checksum"):
            store.open(answer_id=aid, citation=alias)
    close(reader)


def test_shared_header_reuse_and_concurrent_answer_retries(corpus, tmp_path):
    path = tmp_path / "saved.db"
    with TableEvidenceArchive(path, "lake"):
        pass

    def publish(_):
        r = CompactRowServer(corpus, library_id="lake")
        try:
            rows = r.call("search_passages", {"query": "Hazel Bend"})["rowCitations"]["field.md"]
            bound = r.bind_answer(f"At both sites [{rows['5']}, {rows['6']}].")
            with TableEvidenceArchive(path, "lake") as store:
                return store.save(r, bound)
        finally:
            close(r)

    with ThreadPoolExecutor(max_workers=3) as pool:
        ids = list(pool.map(publish, range(6)))
    assert len(set(ids)) == 1
    with TableEvidenceArchive(path, "lake") as store:
        assert {k: v["items"] for k, v in store.inventory().items()} == {
            "answer": 1,
            "row": 2,
            "header": 1,
            "revision": 1,
        }


def test_cli_reopens_without_live_source_and_respects_revocation(corpus, tmp_path):
    reader = CompactRowServer(corpus, library_id="lake")
    a, _, bound = answer(reader)
    close(reader)
    binding = tmp_path / "binding.json"
    binding.write_text(json.dumps(bound))
    cmd = [
        sys.executable,
        "-m",
        "fli_demo.table_evidence_archive",
        "--db",
        str(tmp_path / "saved.db"),
        "--library-id",
        "lake",
    ]
    aid = json.loads(subprocess.check_output(cmd + ["save", "--corpus", str(corpus), "--binding", str(binding)]))[
        "answerId"
    ]
    (corpus / "field.md").unlink()
    result = json.loads(subprocess.check_output(cmd + ["open", a, "--answer-id", aid]))
    assert result["sources"][1]["text"] == "| Pine Marsh | 3 | 11 |\n"
    subprocess.run(cmd + ["revoke", bound["citations"][a]], check=True, capture_output=True)
    denied = subprocess.run(cmd + ["answer", aid], text=True, capture_output=True)
    assert denied.returncode != 0 and "revoked" in denied.stderr and not denied.stdout
