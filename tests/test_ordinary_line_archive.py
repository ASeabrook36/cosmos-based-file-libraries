import copy
import hashlib
import json
import subprocess
import sys

import pytest

from fli_demo.compact_table_citations_mcp import CompactRowServer, fingerprint
from fli_demo.ordinary_line_archive import OrdinaryLineArchive
from fli_demo.table_answer_client import TableAnswerClient
from fli_demo.table_evidence_archive import TableEvidenceArchive

TABLE = (
    "# Measurements\r\n\r\n| Site | Max (m) | Min (m) |\r\n| --- | --- | --- |\r\n"
    "| Ivory | 13 | 9 |\r\n| Onyx | 16 | 12 |\r\n"
)
ANSWER = "Écart 🌿 [levées.md:L5-L6]."


@pytest.fixture
def corpus(tmp_path):
    d = tmp_path / "corpus"
    d.mkdir()
    (d / "levées.md").write_bytes(TABLE.encode())
    return d


def rebound(binding):
    body = {k: v for k, v in binding.items() if k != "bindingSHA256"}
    return {**body, "bindingSHA256": fingerprint(body)}


def test_exact_unicode_offsets_and_shared_canonical_evidence(corpus, tmp_path):
    db = tmp_path / "archive.db"
    with TableAnswerClient(corpus, "survey") as client:
        client.search("Ivory Onyx max measurements")
        saved = client.bind(ANSWER)
        live = client.open(saved, 1)
        with OrdinaryLineArchive(db, "survey") as store:
            rec = store.save_lines(client, saved)
            assert store.save_lines(client, saved) == rec
            link = rec["links"][0]
            assert ANSWER[link["start"] : link["end"]] == "levées.md:L5-L6"
            opened = store.open_line(link["id"])
            assert store.last_reads == {"ordinaryLine": 1, "revision": 1, "row": 2, "header": 1}
            assert {k: opened[k] for k in ("row", "header")} == live
            assert opened["row"]["text"] == "| Ivory | 13 | 9 |\r\n| Onyx | 16 | 12 |\r\n"
            assert opened["bindingSHA256"] == saved["bindingSHA256"]
            assert opened["answerSHA256"] == hashlib.sha256(ANSWER.encode()).hexdigest()
    compact = CompactRowServer(corpus, library_id="survey")
    try:
        aliases = compact.call("search_passages", {"query": "Ivory Onyx"})["rowCitations"]["levées.md"]
        bound = compact.bind_answer(f"Maximums [{aliases['5']}, {aliases['6']}].")
        assert list(bound["citations"].values()) == opened["canonicalRows"]
        with TableEvidenceArchive(db, "survey") as other:
            other.save(compact, bound)
            assert {k: v["items"] for k, v in other.inventory().items()} == {
                "answer": 1,
                "ordinaryLine": 1,
                "revision": 1,
                "row": 2,
                "header": 1,
            }
            assert other.open(citation=opened["canonicalRows"][1])["sources"][1]["text"] == "| Onyx | 16 | 12 |\r\n"
    finally:
        compact.library.db.close()
        if compact.grid:
            compact.grid.db.close()


def test_forged_malformed_and_mixed_bindings_fail_before_retention(corpus, tmp_path):
    with TableAnswerClient(corpus, "survey") as c, OrdinaryLineArchive(tmp_path / "saved", "survey") as db:
        c.search("Ivory Onyx")
        good = c.bind(ANSWER)
        for attr, value in [("start", False), ("end", 3), ("reference", "levées.md:L6")]:
            modified = copy.deepcopy(good)
            modified["links"][0][attr] = value
            with pytest.raises(ValueError):
                db.save_lines(c, rebound(modified))
        for attr, value in [
            ("first", 6),
            ("last", 46),
            ("header", 5),
            ("library", "foreign"),
            ("document", "different.md"),
        ]:
            modified = copy.deepcopy(good)
            modified["links"][0]["target"][attr] = value
            with pytest.raises(ValueError):
                db.save_lines(c, rebound(modified))
        mixed = copy.deepcopy(good)
        mixed["links"].append({"format": "office", "reference": "secret.xlsx.md:L3"})
        with pytest.raises(ValueError, match="Only ordinary Markdown"):
            db.save_lines(c, rebound(mixed))
        for bad in (None, {}, c.bind("no source"), {**good, "bindingSHA256": "altered"}):
            with pytest.raises(ValueError):
                db.save_lines(c, bad)
        with TableAnswerClient(corpus, "survey") as unseen, pytest.raises(ValueError, match="delivered evidence"):
            db.save_lines(unseen, good)
        assert db.inventory() == {}


def test_access_scope_rollback_and_revocation_with_unlinked_prose(corpus, tmp_path):
    (corpus / "west.md").write_text(TABLE.replace("Ivory", "Juniper"))
    db = tmp_path / "store"
    policy = {"levées.md"}
    text = "Private planning note. [levées.md:L5] and [west.md:L5]. External text [never-seen.md:L9]."

    def allow(library, doc, sha):
        return library == "survey" and doc in policy

    with TableAnswerClient(corpus, "survey") as c, OrdinaryLineArchive(db, "survey", allow_revision=allow) as store:
        c.search("Ivory")
        c.search("Juniper")
        bound = c.bind(text)
        assert len(bound["links"]) == 2
        with pytest.raises(PermissionError):
            store.save_lines(c, bound)
        assert store.inventory() == {}
        policy.add("west.md")
        rec = store.save_lines(c, bound)
        assert "Private planning note" not in json.dumps(rec, ensure_ascii=False)
        assert "never-seen" not in db.read_bytes().decode(errors="ignore")
        assert "Private planning note" not in db.read_bytes().decode(errors="ignore")
        a, b = (r["id"] for r in rec["links"])
        secret_token = store.open_line(b)["canonicalRows"][0]
        policy.remove("west.md")
        with pytest.raises(PermissionError):
            store.open_line(b)
        assert store.last_reads == {"ordinaryLine": 1, "revision": 1}
        open_a = store.open_line(a)
        assert open_a["row"]["document"] == "levées.md" and "west.md" not in json.dumps(open_a)
        store.set_revision_access(secret_token, allowed=False)
        policy.add("west.md")
        with pytest.raises(PermissionError):
            store.open_line(b)
        with pytest.raises(PermissionError):
            store.save_lines(c, bound)
        with OrdinaryLineArchive(db, "foreign") as other:
            with pytest.raises(KeyError):
                other.open_line(a)
            with pytest.raises(ValueError):
                other.save_lines(c, bound)


def test_cli_retains_the_old_revision_independently_across_processes(corpus, tmp_path):
    with TableAnswerClient(corpus, "survey") as c:
        c.search("Ivory")
        old = c.bind(ANSWER)
    file = tmp_path / "bound.json"
    file.write_text(json.dumps(old))
    base = [
        sys.executable,
        "-m",
        "fli_demo.ordinary_line_archive",
        "--db",
        str(tmp_path / "store"),
        "--library-id",
        "survey",
    ]
    cmd = base + ["save", "--corpus", str(corpus), "--search", "Ivory", "--binding", str(file)]
    receipt = json.loads(subprocess.check_output(cmd))
    first = receipt["links"][0]["id"]
    (corpus / "levées.md").write_bytes(TABLE.replace("13 | 9", "33 | 8").encode())
    replay = subprocess.run(cmd, text=True, capture_output=True)
    assert replay.returncode == 2 and "evidence" in replay.stderr and not replay.stdout
    with TableAnswerClient(corpus, "survey") as c:
        c.search("Ivory")
        file.write_text(json.dumps(c.bind(ANSWER)))
    new = json.loads(subprocess.check_output(cmd))["links"][0]["id"]
    assert first != new
    (corpus / "levées.md").unlink()
    for click, val in ((first, "13 | 9"), (new, "33 | 8")):
        res = json.loads(subprocess.check_output(base + ["open", click]))
        assert val in res["row"]["text"]
    token = json.loads(subprocess.check_output(base + ["open", first]))["canonicalRows"][0]
    subprocess.run(base + ["revoke", token], check=True, capture_output=True)
    blocked = subprocess.run(base + ["open", first], text=True, capture_output=True)
    assert blocked.returncode == 2 and "revoked" in blocked.stderr and not blocked.stdout
    assert "33 | 8" in json.loads(subprocess.check_output(base + ["open", new]))["row"]["text"]
