import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from openpyxl import Workbook

from fli.errors import ApiError
from fli_demo.native_key_cli import KeyServer
from fli_demo.native_key_records import NativePlan
from fli_demo.native_key_store import KeyStore
from fli_demo.native_source import import_library


def make_source(tmp, edition="one", count=142, *, selected=False):
    original = tmp / edition / "originals"
    original.mkdir(parents=True)
    path = original / "keys.xlsx"
    wb = Workbook()
    first = wb.active
    first.title = "Rates"
    first.append(["ZIP", "DestinationID", "FiscalYear", "Label", "Value"])
    for i in range(count):
        first.append(
            [
                501 if i == 0 else "00501",
                "A-4",
                2025 if i % 3 == 0 else 2026 if i % 3 == 1 else None,
                f"{edition}|\\ row {i}",
                i,
            ]
        )
    first["A2"].number_format = "00000"
    second = wb.create_sheet("Additional")
    second.append(["ZIP", "FiscalYear", "Label"])
    second.append(["00501", 2026, "Different sheet"])
    wb.save(path)
    out = tmp / edition / "native"
    import_library(original, out, {"keys.xlsx": {"Rates": [2, 4]}} if selected else None)
    return original, out


def plan(tmp, edition="one", count=142):
    org, out = make_source(tmp, edition, count)
    return NativePlan.build(out, "keys.xlsx", org)


def lookup(store, **kw):
    return store.lookup("zip", "00501", agent="reader", **kw)


def collect(store, **kw):
    first = lookup(store, **kw)
    packet = first
    rows = packet["boundCells"][:]
    while packet["match"]["nextOffset"] is not None:
        packet = lookup(store, offset=packet["match"]["nextOffset"], expected_result=first["match"]["resultId"], **kw)
        rows.extend(packet["boundCells"])
    return first, rows


def test_complete_duplicates_native_bounds_scopes_partial_and_continuation(tmp_path):
    store = KeyStore.create(tmp_path, "lib")
    try:
        store.publish("doc", plan(tmp_path))
        first, rows = collect(store)
        assert first["match"]["matchedRows"] == len(rows) == 143
        assert len({r["rowCitation"] for r in rows}) == len(rows)
        assert rows[0]["cells"][0]["value"] == "00501" and rows[0]["cells"][3]["value"] == "one|\\ row 0"
        assert first["match"]["nextOffset"] == 8 and not first["match"]["complete"]
        row = first["match"]["rows"][0]
        assert store.resolve(row["handle"], agent="reader")["nativeRow"] == 2
        sep, scoped = collect(store, fiscal_year=2026)
        assert sep["match"]["matchesWithoutVerifiedFiscalYear"] == 47 and len(scoped) == 48
        sheet, small = collect(store, table="doc:1:sheet:1")
        assert sheet["match"]["complete"] and len(small) == 1 and small[0]["cells"][2]["value"] == "Different sheet"
        assert not store.lookup("ZIP", "501", agent="reader")["match"]["rows"]
        with pytest.raises(ApiError):
            lookup(store, offset=8)
        with pytest.raises(ValueError, match="stale table"):
            lookup(store, table="doc:0:sheet:0")
    finally:
        store.close()


def test_idempotence_partition_and_generation_visibility(tmp_path):
    initial = plan(tmp_path, "one", 3)
    update = plan(tmp_path, "two", 3)
    a = KeyStore.create(tmp_path, "lib", kind="personal", bound_agent="reader")
    b = KeyStore.create(tmp_path, "other")
    try:
        assert a.publish("doc", initial, expected_generation=0)["generation"] == 1
        b.publish("doc", initial)
        assert not a.publish("doc", initial, expected_generation=1)["changed"]
        before = lookup(a, limit=1)
        handle = before["match"]["rows"][0]["handle"]
        with pytest.raises(ApiError):
            b.resolve(handle, agent="reader")
        with pytest.raises(ApiError):
            a.lookup("ZIP", "00501", agent="foreign")
        with pytest.raises(ApiError):
            a.publish("doc", update, expected_generation=0)
        assert a.publish("doc", update, expected_generation=1)["generation"] == 2
        with pytest.raises(ApiError):
            a.resolve(handle, agent="reader")
        with pytest.raises(ApiError):
            lookup(a, offset=1, expected_result=before["match"]["resultId"])
        assert a.retire("doc", expected_generation=2)
        assert a.publish("doc", initial, expected_generation=3)["generation"] == 4
        assert b.resolve(lookup(b)["match"]["rows"][0]["handle"], agent="reader")["nativeRow"] == 2
    finally:
        a.close()
        b.close()


def test_failed_publish_rolls_back_prior_data_and_corrupt_item_is_rejected(tmp_path):
    store = KeyStore.create(tmp_path, "lib")
    try:
        first = plan(tmp_path, "one", 2)
        second = plan(tmp_path, "two", 3)
        store.publish("doc", first)
        before = lookup(store)
        bad = replace(second, records={**second.records, "last-bad-key": "x" * 70000})
        with pytest.raises(ValueError, match="64 KiB"):
            store.publish("doc", bad)
        assert lookup(store) == before
        assert store.db.execute("SELECT count(*) FROM exact_item WHERE generation=2").fetchone()[0] == 0
        store.db.execute("UPDATE exact_item SET data=? WHERE id='s:0:0'", (b"{}",))
        with pytest.raises(ValueError, match="corrupt"):
            lookup(store)
    finally:
        store.close()


def test_reader_stays_on_original_snapshot_during_replacement(tmp_path, monkeypatch):
    a = plan(tmp_path, "one", 3)
    b = plan(tmp_path, "two", 3)
    store = KeyStore.create(tmp_path, "lib")
    store.publish("doc", a)
    entered = threading.Event()
    released = threading.Event()
    old_row = store._row

    def hold(*args):
        entered.set()
        assert released.wait(10)
        return old_row(*args)

    monkeypatch.setattr(store, "_row", hold)

    def writer():
        assert entered.wait(10)
        other = KeyStore(tmp_path, "lib")
        try:
            other.publish("doc", b, expected_generation=1)
        finally:
            other.close()
            released.set()

    try:
        with ThreadPoolExecutor(max_workers=1) as ex:
            future = ex.submit(writer)
            old = lookup(store)
            future.result()
        assert old["boundCells"][0]["cells"][3]["value"].startswith("one")
        assert lookup(store)["boundCells"][0]["cells"][3]["value"].startswith("two")
        with pytest.raises(ApiError):
            store.resolve(old["match"]["rows"][0]["handle"], agent="reader")
    finally:
        store.close()


def test_partial_snapshots_and_the_mcp_contract(tmp_path):
    org, out = make_source(tmp_path, count=5, selected=True)
    with pytest.raises(ValueError, match="sampled"):
        NativePlan.build(out, "keys.xlsx", org)
    plan_ = NativePlan.build(out, "keys.xlsx", org, allow_samples=True)
    s = KeyStore.create(tmp_path, "example")
    try:
        s.publish("doc", plan_)
        rpc = KeyServer(s, "reader")
        packet = rpc.call("lookup_rows", {"field": "zip", "value": "00501"})
        assert packet["match"]["matchedRows"] == 3 and not packet["match"]["complete"]
        assert packet["match"]["includesSampledSnapshot"]
        assert [x["name"] for x in rpc.tool_list()] == ["lookup_rows"]
        with pytest.raises(ValueError):
            rpc.call("lookup_rows", {"field": "zip", "value": "00501", "extra": 1})
        f = next((out / "corpus").glob("*.md"))
        f.write_text(f.read_text() + "more\n")
        with pytest.raises(ValueError, match="sealed"):
            NativePlan.build(out, "keys.xlsx", org, allow_samples=True)
    finally:
        s.close()


def test_two_conditional_writers_only_one_publishes(tmp_path):
    original = plan(tmp_path, "one", 2)
    next_plans = [plan(tmp_path, label, 2) for label in ("two", "three")]
    store = KeyStore.create(tmp_path, "lib")
    store.publish("doc", original)
    gate = threading.Barrier(2)

    def attempt(prepared):
        worker = KeyStore(tmp_path, "lib")
        try:
            gate.wait(timeout=5)
            try:
                return worker.publish("doc", prepared, expected_generation=1)["generation"]
            except ApiError as error:
                assert error.code == "document_changed"
                return "stale"
        finally:
            worker.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(attempt, next_plans))
        assert set(outcomes) == {2, "stale"}
        new = lookup(store)
        assert {r["handle"]["generation"] for r in new["match"]["rows"]} == {2}
        assert {r[0] for r in store.db.execute("SELECT DISTINCT generation FROM exact_item")} == {2}
    finally:
        store.close()


def test_unknown_year_in_sampling_cannot_establish_global_absence(tmp_path):
    org, out = make_source(tmp_path, count=5, selected=True)
    partial = NativePlan.build(out, "keys.xlsx", org, allow_samples=True)
    store = KeyStore.create(tmp_path, "lib")
    try:
        store.publish("doc", partial)
        p = store.lookup("ZIP", "00009", fiscal_year=2050, agent="reader")
        assert p["match"]["matchedRows"] == 0 and not p["match"]["complete"]
        p = lookup(store, table="doc:1:sheet:1", fiscal_year=2050)
        assert p["match"]["complete"] and not p["match"]["includesSampledSnapshot"]
    finally:
        store.close()


def test_bucket_encodings_return_identical_native_packets_and_reject_missing_bucket(tmp_path):
    from fli_demo.native_key_buckets import BucketStore, SmallBucketStore
    from fli_demo.native_key_records import key_id

    prepared = plan(tmp_path)
    stores = [c.create(tmp_path, "lib") for c in (KeyStore, BucketStore, SmallBucketStore)]
    try:
        for store in stores:
            store.publish("doc", prepared)
        for args in ({}, {"fiscal_year": 2025}, {"table": "doc:1:sheet:1"}, {"limit": 3}):
            packets = [lookup(s, **args) for s in stores]
            assert packets[0] == packets[1] == packets[2]
        paginated = [collect(s) for s in stores]
        assert paginated[0] == paginated[1] == paginated[2]
        for s in stores[1:]:
            missing = key_id("zip", "00000", 0)[2 : 2 + s.width]
            s.db.execute("DELETE FROM exact_item WHERE doc='doc' AND id=?", ("b:" + missing,))
            with pytest.raises(ValueError, match="Missing or corrupt"):
                s.lookup("zip", "00000", agent="reader")
    finally:
        for s in stores:
            s.close()


def test_bucket_splitting_recovers_every_verified_identity(tmp_path):
    from fli_demo.native_key_buckets import bucket_plan, unpack_head
    from fli_demo.native_key_records import key_id

    p = plan(tmp_path, count=2)
    heads = {}
    for v in range(180):
        value = f"{v:05}"
        heads[key_id("zip", value, 0)] = {
            "field": "zip",
            "value": value,
            "total": 1,
            "scopes": {"2026": 1},
            "rows": [[0, v + 1, 0, 2026]],
        }
    split = bucket_plan(replace(p, records=heads), 1, target=170)
    branches = [v for v in split.records.values() if "children" in v]
    assert branches
    for digest, expected in heads.items():
        full = digest[2:]
        prefix = full[:1]
        while "children" in (item := split.records["b:" + prefix]):
            assert full[len(prefix)] in item["children"]
            prefix = full[: len(prefix) + 1]
        candidates = item["entries"][full[len(prefix) : len(prefix) + 6]]
        assert [unpack_head(x) for x in candidates if key_id(x[1], x[2], x[0]) == digest] == [expected]


def test_interrupted_stage_retains_old_active_and_resumes_across_open(tmp_path):
    from fli_demo.native_key_staging import StagedPublication

    old = plan(tmp_path, "old", 3)
    new = plan(tmp_path, "new", 4)
    a = KeyStore.create(tmp_path, "lib")
    try:
        a.publish("doc", old, expected_generation=0)
        old_packet = lookup(a)
        h = old_packet["match"]["rows"][0]["handle"]
        stage = StagedPublication(a, "doc", new)
        ticket = stage.reserve(expected_generation=1)
        assert ticket.generation == 2
        assert stage.batch(ticket, limit=1, offset=0)["created"] == 1
        assert lookup(a) == old_packet
        assert a.resolve(h, agent="reader")["nativeRow"] == 2
        assert stage.collect() == 0
    finally:
        a.close()
    b = KeyStore(tmp_path, "lib")
    try:
        stage = StagedPublication(b, "doc", new)
        assert stage.reserve(expected_generation=1) == ticket
        assert stage.batch(ticket, limit=1, offset=0) == {"next": 1, "created": 0, "replayed": True}
        with pytest.raises(ValueError, match="skip"):
            stage.batch(ticket, offset=2)
        with pytest.raises(ValueError, match="unstaged"):
            stage.certify(ticket)
        with pytest.raises(ValueError, match="verified"):
            stage.activate(ticket)
        assert lookup(b) == old_packet
        assert stage.run(expected_generation=1)["state"] == "published"
        assert stage.run(expected_generation=1)["state"] == "already_published"
        assert lookup(b)["boundCells"][0]["cells"][3]["value"].startswith("new")
        with pytest.raises(ApiError):
            b.resolve(h, agent="reader")
        assert {r[0] for r in b.db.execute("SELECT DISTINCT generation FROM exact_item")} == {2}
    finally:
        b.close()


def test_staged_generation_fences_competing_writers_retirement_and_foreign_tickets(tmp_path):
    from fli_demo.native_key_staging import StagedPublication

    p = plan(tmp_path, "one", 4)
    q = plan(tmp_path, "two", 3)
    a = KeyStore.create(tmp_path, "a")
    b = KeyStore.create(tmp_path, "b")
    try:
        first = StagedPublication(a, "doc", p)
        foreign = StagedPublication(b, "doc", p)
        rival = StagedPublication(a, "doc", q)
        t = first.reserve(expected_generation=0)
        foreign.reserve(expected_generation=0)
        with pytest.raises(ApiError):
            foreign.batch(t)
        first.batch(t, limit=1)
        assert a._catalog() == {}
        with pytest.raises(ApiError):
            rival.reserve(expected_generation=0, supersede=True)
        with pytest.raises(ApiError):
            rival.reserve(expected_generation=1)
        v = rival.reserve(expected_generation=1, supersede=True)
        assert v.generation == 2
        for previous in (first.batch, first.certify, first.activate):
            with pytest.raises(ApiError):
                previous(t)
        assert rival.collect() == 1
        rival.batch(v, limit=1)
        assert rival.collect() == 0
        assert a.retire("doc", expected_generation=2)
        assert a._catalog() == {}
        with pytest.raises(ApiError):
            rival.activate(v)
        assert first.run(expected_generation=3)["generation"] == 4
        assert {r[0] for r in a.db.execute("SELECT DISTINCT generation FROM exact_stage_progress")} == {4}
    finally:
        a.close()
        b.close()


def test_staged_source_corruption_and_control_mutation_fail_closed(tmp_path):
    from fli_demo.native_key_staging import StagedPublication

    p = plan(tmp_path, "new", 3)
    s = KeyStore.create(tmp_path, "lib")
    try:
        stage = StagedPublication(s, "doc", p)
        t = stage.reserve(expected_generation=0)
        first = stage.ids[0]
        saved = stage.plan.records[first]
        stage.plan.records[first] = {"modified": True}
        with pytest.raises(ValueError, match="changed"):
            stage.batch(t)
        stage.plan.records[first] = saved
        record = s.item("doc", t.generation, first, {"wrong": True})
        s.db.execute("INSERT INTO exact_item VALUES(?,?,?,?,?)", record)
        with pytest.raises(ValueError, match="conflicting"):
            stage.batch(t)
        s.db.execute("DELETE FROM exact_item WHERE id=?", (first,))
        assert stage.batch(t)["next"] == len(stage.ids)
        s.db.execute("UPDATE exact_item SET digest='wrong' WHERE id=?", (first,))
        with pytest.raises(ValueError, match="differs"):
            stage.certify(t)
        s.db.execute("UPDATE exact_item SET digest=? WHERE id=?", (s.item("doc", 1, first, saved)[3], first))
        stage.certify(t)
        stage.plan.routing["extra"] = [2060]
        with pytest.raises(ValueError, match="control metadata"):
            stage.activate(t)
        assert s._catalog() == {}
    finally:
        s.close()
