import codecs
import hashlib
import json
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from fli.errors import ApiError
from fli_demo.context_projection import Projection

RULE = "# Orchard charter\r\n\r\n## North gate\r\n\r\n### Blue relay\r\nDépose the violet token at dawn.\r\n"
REGISTER = (
    "# Clerk ledger\n## Decision dates\n| Instrument | Clock | Effective | Status |\n| --- | --- | --- | --- |\n"
    "| [Orchard](orchard.md) | receipt | 8 March 2028 | adopted |\n"
    "| [Other](other.md) | deposit | 1 June 2028 | proposed |\n"
)


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def body_hit(store, raw=None):
    data = RULE.encode() if raw is None else raw
    original = data.decode("utf-8-sig")
    loc = {"nodeId": "n3", "charStart": original.index("Dépose"), "charEnd": len(original)}
    return {
        "libraryId": store.library_id,
        "documentId": "doc-10",
        "generation": 1,
        "sourceSHA256": checksum(data),
        "location": loc,
        "text": "Dépose the violet token at dawn.\r\n",
    }


@pytest.fixture
def store(tmp_path):
    p = Projection.create(tmp_path, "lib-9")
    p.publish("doc-10", "orchard.md", RULE.encode())
    p.publish("reg-18", "register.md", REGISTER.encode())
    yield p
    p.close()


def test_stable_exact_location_and_dependency_revalidation(store):
    original_handle = store.bind(body_hit(store), "reader")
    packet = store.attach("Which clock controls delivery?", [original_handle], "reader")
    assert packet["handles"][0] == original_handle and packet["rankedCount"] == 1
    assert store.read_many(packet["handles"], "reader", library_revision=packet["libraryRevision"]) == packet["sources"]
    lines = set()
    originals = {"doc-10": RULE, "reg-18": REGISTER}
    for item, handle in zip(packet["sources"], packet["handles"], strict=True):
        raw = originals[handle["documentId"]]
        first, last = handle["startLine"], handle["endLine"]
        assert item["text"] == "".join(raw.splitlines(keepends=True)[first - 1 : last])
        assert item["source_sha256"] == checksum(raw.encode())
        lines.update((handle["documentId"], n) for n in range(first, last + 1))
    assert {("doc-10", n) for n in (1, 3, 5, 6)} <= lines
    assert {("reg-18", n) for n in (1, 2, 3, 5)} <= lines
    assert ("reg-18", 6) not in lines
    manifest = store.manifest("doc-10", "reader")
    assert manifest["originalBlobPath"] == "lib-9/doc-10/original/1/orchard.md"
    assert "Dépose" not in json.dumps(manifest["projection"], ensure_ascii=False)
    store.publish("reg-18", "register.md", REGISTER.replace("8 March", "9 March").encode())
    assert store.read_many([original_handle], "reader") == packet["sources"][:1]
    with pytest.raises(ApiError, match="revision"):
        store.read_many(packet["handles"], "reader")
    with pytest.raises(ApiError, match="Repeat retrieval"):
        store.read_many(packet["handles"], "reader", library_revision=packet["libraryRevision"])
    current = store.attach("Which clock controls delivery?", [original_handle], "reader")
    assert any("9 March" in s["text"] for s in current["sources"])


def test_adding_new_register_invalidates_decision_without_rewriting_original(store):
    handle = store.bind(body_hit(store), "reader")
    first = store.attach("Which clock?", [handle], "reader")
    before = store.manifest("doc-10", "reader")
    store.publish("extra", "extra.md", REGISTER.replace("8 March", "9 March").encode())
    assert store.manifest("doc-10", "reader") == before
    assert store.read_many(first["handles"], "reader") == first["sources"]
    with pytest.raises(ApiError) as err:
        store.read_many(first["handles"], "reader", library_revision=first["libraryRevision"])
    assert err.value.code == "library_changed"


def test_reopen_retry_and_abandoned_write_are_atomic(store, tmp_path):
    packet = store.search("violet token", "reader")
    assert not store.publish("doc-10", "orchard.md", RULE.encode())["changed"]
    assert store.search("violet token", "reader") == packet
    reopened = Projection(tmp_path, store.library_id)
    assert reopened.search("violet token", "reader") == packet
    reopened.close()
    store.db.execute(
        "CREATE TEMP TRIGGER reject_insert BEFORE INSERT ON passage BEGIN SELECT RAISE(ABORT,'injected failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="injected failure"):
        store.publish("doc-10", "orchard.md", RULE.replace("violet", "yellow").encode(), expected_generation=1)
    assert store.search("violet token", "reader") == packet
    with pytest.raises((ValueError, UnicodeError)):
        store.publish("doc-10", "orchard.md", b"\xff", expected_generation=1)
    assert store.read_many(packet["handles"], "reader") == packet["sources"]


def test_only_changed_document_is_rewritten(store):
    store.db.execute(
        "CREATE TEMP TRIGGER other_write BEFORE UPDATE ON document "
        "WHEN OLD.id='doc-10' BEGIN SELECT RAISE(ABORT,'wrong doc'); END"
    )
    for table in ("heading_term", "rule_term", "passage"):
        store.db.execute(
            f"CREATE TEMP TRIGGER keep_{table} BEFORE DELETE ON {table} "
            "WHEN OLD.doc='doc-10' BEGIN SELECT RAISE(ABORT,'wrong doc'); END"
        )
    p = store.search("violet token", "reader")
    store.publish("reg-18", "register.md", REGISTER.replace("8 March", "3 May").encode())
    assert store.retire("reg-18") and not store.retire("reg-18")
    q = store.search("violet token", "reader")
    assert q["sources"][0] == p["sources"][0]
    assert all(s["document"] != "reg-18" for s in q["sources"])
    with pytest.raises(ApiError):
        store.manifest("reg-18", "reader")


def test_generation_fence_survives_same_byte_replacement_and_recreation(store):
    handle = store.bind(body_hit(store), "reader")
    store.publish("doc-10", "orchard.md", RULE.replace("dawn", "dusk").encode())
    store.publish("doc-10", "orchard.md", RULE.encode())
    assert store.manifest("doc-10", "reader")["generation"] == 3
    with pytest.raises(ApiError):
        store.read_many([handle], "reader")
    assert store.retire("doc-10", expected_generation=3)
    with pytest.raises(ApiError):
        store.read_many([handle], "reader")
    store.publish("doc-10", "orchard.md", RULE.encode(), expected_generation=3)
    assert store.manifest("doc-10", "reader")["generation"] == 4
    with pytest.raises(ApiError):
        store.bind(body_hit(store), "reader")


def test_access_hidden_library_and_duplicate_file_names(store, tmp_path):
    other = Projection.create(tmp_path, "lib-10", kind="personal", bound_agent="alice")
    other.publish("doc-10", "orchard.md", RULE.encode())
    handle = store.bind(body_hit(store), "reader")
    with pytest.raises(ApiError) as err:
        other.read_many([handle], "alice")
    assert err.value.code == "invalid_reference"
    for reader in ("eve", None):
        for operation in (
            lambda reader=reader: other.search("violet", reader),
            lambda reader=reader: other.manifest("doc-10", reader),
            lambda reader=reader: other.read_many([], reader),
            lambda reader=reader: other.bind({}, reader),
            lambda reader=reader: other.attach("violet", [handle], reader),
        ):
            with pytest.raises(ApiError) as err:
                operation()
            assert err.value.code in {"missing_agent_id", "library_not_bound_to_agent"}
    with pytest.raises(ApiError):
        Projection.create(tmp_path, "lib-10", kind="personal", bound_agent="eve")
    assert not any("register" in s["text"] for s in other.search("register", "alice")["sources"])
    other.retire_library()
    with pytest.raises(ApiError) as err:
        other.search("violet", "alice")
    assert err.value.code == "library_not_found"
    with pytest.raises(ApiError):
        other.publish("new", "new.md", RULE.encode())
    other.close()
    store.publish("doc-20", "orchard.md", b"# Other leaf\nSomebody else.\n")
    packet = store.attach("Which clock?", [handle], "reader")
    assert not any("8 March" in s["text"] for s in packet["sources"])


def test_integrity_bounds_ambiguous_offsets_bom_and_unicode(tmp_path):
    p = Projection.create(tmp_path, "library")
    raw = codecs.BOM_UTF8 + RULE.encode()
    p.publish("doc-10", "orchard.md", raw)
    hit = body_hit(p, raw)
    h = p.bind(hit, "reader")
    assert p.read_many([h], "reader")[0]["text"] == hit["text"]
    title = dict(h, nodeId="n1", startLine=1, endLine=1)
    assert p.read_many([title], "reader")[0]["text"].startswith("\ufeff#")
    for broken in (
        dict(h, generation=True),
        dict(h, startLine=1),
        dict(h, endLine=900),
        dict(h, sourceSHA256="same"),
        dict(h, projectionSHA256="other"),
    ):
        with pytest.raises(ApiError):
            p.read_many([broken], "reader")
    for broken in (
        dict(hit, text="some chunk from another offset"),
        dict(hit, location=dict(hit["location"], charStart=1)),
        dict(hit, generation=False),
    ):
        with pytest.raises(ApiError):
            p.bind(broken, "reader")
    with pytest.raises(ValueError):
        p.publish("../bad", "leaf.md", raw)
    p.close()
    p = Projection(tmp_path, "library")
    p.db.execute("UPDATE document SET body=?", (b"different bytes",))
    with pytest.raises(ApiError) as err:
        p.read_many([h], "reader")
    assert err.value.code == "integrity_failure"
    p.close()


def test_concurrent_replacements_compare_and_swap(store, tmp_path):
    barrier = threading.Barrier(2)

    def update(color):
        p = Projection(tmp_path, store.library_id)
        try:
            barrier.wait()
            return p.publish("doc-10", "orchard.md", RULE.replace("violet", color).encode(), expected_generation=1)[
                "generation"
            ]
        except ApiError as exc:
            return exc.code
        finally:
            p.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(update, ["blue", "gold"])) == {2, "document_changed"}


def test_read_snapshot_cannot_mix_revisions(store, tmp_path, monkeypatch):
    writer = Projection(tmp_path, store.library_id)
    current_packet = store._packet

    def race(query, base, revision, govern):
        writer.publish("reg-18", "register.md", REGISTER.replace("8 March", "NEW MAY").encode())
        return current_packet(query, base, revision, govern)

    monkeypatch.setattr(store, "_packet", race)
    old = store.search("violet token", "reader")
    assert "8 March" in "".join(x["text"] for x in old["sources"])
    assert "NEW MAY" not in "".join(x["text"] for x in old["sources"])
    monkeypatch.setattr(store, "_packet", current_packet)
    assert "NEW MAY" in "".join(x["text"] for x in store.search("violet token", "reader")["sources"])
    writer.close()


def test_cli_packet_round_trip_and_stale_error(tmp_path):
    folder = tmp_path / "originals"
    folder.mkdir()
    (folder / "orchard.md").write_bytes(RULE.encode())
    (folder / "register.md").write_bytes(REGISTER.encode())
    base = [
        sys.executable,
        "-m",
        "fli_demo.context_projection_cli",
        "--store",
        str(tmp_path / "db"),
        "--library",
        "test",
    ]

    def call(*args, data=None, good=True):
        p = subprocess.run(
            [*base, *args], input=json.dumps(data) if data is not None else None, text=True, capture_output=True
        )
        assert (p.returncode == 0) is good, p.stderr
        return json.loads(p.stdout if good else p.stderr)

    call("create")
    assert all(d["changed"] for d in call("sync", str(folder)))
    assert not any(d["changed"] for d in call("sync", str(folder)))
    args = ["--agent", "demo"]
    q = "Where should I put the violet token?"
    bare = call("search", *args, "--passages-only", q)
    full = call("search", *args, q)
    assert call("attach", *args, q, "-", data=bare) == full
    assert call("read", *args, "-", data=full) == full["sources"]
    assert call("manifest", *args, "orchard.md")["sourceSHA256"] == checksum(RULE.encode())
    call("retire", "register.md")
    assert call("read", *args, "-", data=full, good=False)["error"]["code"] == "library_changed"
