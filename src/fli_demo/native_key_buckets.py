"""Pack exact native key heads into bounded deterministic local point-read buckets."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from .context_projection_records import packed, sha
from .native_key_records import key_id
from .native_key_store import KeyStore

BUCKET_BYTES = 48 * 1024


def pack_head(loc, item, table_count):
    idx = next(i for i in range(table_count) if key_id(item["field"], item["value"], i) == loc)
    body = [[line, page, year] for _, line, page, year in item["rows"]] if "rows" in item else item["scopes"]
    return [idx, item["field"], item["value"], body]


def unpack_head(entry):
    idx, field, value, compact = entry
    if isinstance(compact, dict):
        return {"field": field, "value": value, "total": sum(compact.values()), "scopes": compact}
    scopes = defaultdict(int)
    rows = []
    for line, page, year in compact:
        scopes[str(year)] += 1
        rows.append([idx, line, page, year])
    return {"field": field, "value": value, "total": len(rows), "scopes": dict(scopes), "rows": rows}


def bucket_plan(plan, width, target=BUCKET_BYTES):
    roots = defaultdict(list)
    records = {}
    for loc, item in plan.records.items():
        if len(loc) == 66 and loc.startswith("k:"):
            digest = loc[2:]
            roots[digest[:width]].append((digest, pack_head(loc, item, len(plan.sheets))))
        else:
            records[loc] = item

    def store(prefix, entries):
        keyed = defaultdict(list)
        for h, entry in entries:
            keyed[h[len(prefix) : len(prefix) + 6]].append(entry)
        leaf = {"entries": dict(keyed)}
        if len(packed(leaf).encode()) <= target:
            records["b:" + prefix] = leaf
            return
        if len(prefix) == 64:
            raise ValueError("A single native key head is too large")
        grouped = defaultdict(list)
        for h, entry in entries:
            grouped[h[len(prefix)]].append((h, entry))
        records["b:" + prefix] = {"children": sorted(grouped)}
        for nibble, rows in grouped.items():
            store(prefix + nibble, rows)

    if roots:
        # Every initial bucket has an expected record. Missing a whole bucket cannot report a false zero.
        for i in range(16**width):
            prefix = format(i, f"0{width}x")
            store(prefix, roots.get(prefix, []))
    identity = sha(packed(["native-exact-buckets-v1", width, target, plan.identity]).encode())
    return replace(plan, identity=identity, records=records)


class BucketStore(KeyStore):
    width = 2

    @classmethod
    def layout_root(cls, root):
        return Path(root) / f"key-buckets-{16**cls.width}"

    @classmethod
    def create(cls, root, library, **kwargs):
        initialized = KeyStore.create(cls.layout_root(root), library, **kwargs)
        initialized.close()
        return cls(root, library)

    def __init__(self, root, library):
        super().__init__(self.layout_root(root), library)

    def prepare(self, plan):
        return bucket_plan(plan, self.width)

    def _record(self, doc, gen, loc, *, optional=False):
        if not (loc.startswith("k:") and len(loc) == 66):
            return super()._record(doc, gen, loc, optional=optional)
        digest = loc[2:]
        prefix = digest[: self.width]
        while True:
            bucket = super()._record(doc, gen, "b:" + prefix)
            self.last_reads["sourcePage"] -= 1
            self.last_reads["keyBucket"] += 1
            if "children" not in bucket:
                for entry in bucket["entries"].get(digest[len(prefix) : len(prefix) + 6], ()):
                    sheet, field, value, _ = entry
                    if key_id(field, value, sheet) == loc:
                        return unpack_head(entry)
                break
            next_digit = digest[len(prefix)]
            if next_digit not in bucket["children"]:
                break
            prefix += next_digit
        if optional:
            return None
        raise ValueError("Missing native key in point-read bucket")


class SmallBucketStore(BucketStore):
    width = 3
