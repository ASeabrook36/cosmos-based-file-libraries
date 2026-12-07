"""Local read-only MCP for a trusted connector's revision inventory and original text."""

import argparse
import json
import re
import unicodedata
from collections import defaultdict
from contextlib import ExitStack
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path, PurePosixPath

from fli_demo.section_mcp import Server, serve

TEXT = {"type": "string", "minLength": 1, "maxLength": 2048}
OFFSET = {"type": "integer", "minimum": 0}
NOTICE = (
    "Counts and dates describe indexed revisions of this one connector series. "
    "Earlier or intervening editions may exist."
)
TOOLS = {
    "list_versions": (
        "List the indexed revisions of one verified source series. Supply exactly one connector series_id, "
        "whole literal title, or relative document from a search hit. Follow nextOffset with inventory_revision.",
        {
            "series_id": TEXT,
            "title": TEXT,
            "document": TEXT,
            "offset": OFFSET,
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            "inventory_revision": TEXT,
        },
        [],
    ),
    "open_version": (
        "Open the original text cited by a revision address. By default this opens its declared source header. "
        "Use start_char and max_chars for other UTF-8-decoded character ranges, or continue from nextChar.",
        {"address": TEXT, "start_char": OFFSET, "max_chars": {"type": "integer", "minimum": 1, "maximum": 8192}},
        ["address"],
    ),
}


def digest(data):
    return sha256(data).hexdigest()


def stable_id(parts):
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return digest(raw.encode("utf-8"))


def title_key(title):
    # Keep punctuation and qualifiers. Exact title comparison ignores Unicode composition, case and repeated whitespace.
    return " ".join(unicodedata.normalize("NFC", title).casefold().split())


def string(value, field):
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValueError(f"Invalid {field}")
    return value


class Inventory:
    def __init__(self, originals, manifest, expected_sha256):
        self.root = Path(originals).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Expected original file directory")
        data = Path(manifest).read_bytes()
        self.revision = digest(data)
        if self.revision != expected_sha256:
            raise ValueError("Connector manifest differs from its trusted SHA-256")
        spec = json.loads(data)
        if spec.get("schema") != 1:
            raise ValueError("Unknown connector inventory format")
        self.scope = [string(spec[k], k) for k in ("libraryId", "connectorId")]
        self.series = {}
        self.by_title = defaultdict(list)
        self.by_file = {}
        self.addresses = {}
        for group in spec["series"]:
            self.add(group)

    def path(self, document):
        string(document, "document")
        rel = PurePosixPath(document)
        if rel.is_absolute() or document != rel.as_posix() or rel == PurePosixPath(".") or ".." in rel.parts:
            raise ValueError("Expected a relative, normalized document path")
        p = self.root
        for part in rel.parts:
            p = p / part
            if p.is_symlink():
                raise ValueError("Symbolic source paths are unsupported")
        return p

    def original(self, row):
        try:
            data = self.path(row["document"]).read_bytes()
        except OSError as exc:
            raise ValueError("Original revision is unavailable") from exc
        if digest(data) != row["sha256"]:
            raise ValueError("Original bytes differ from the indexed revision")
        return data.decode("utf-8")

    def add(self, group):
        key = string(group["id"], "series ID")
        title = string(group["title"], "literal title")
        canonical = string(group["canonicalSource"], "canonical source")
        if key in self.series or not group["revisions"]:
            raise ValueError("Expected a distinct nonempty connector series")
        ids = set()
        rows = []
        for r in group["revisions"]:
            rid = string(r["id"], "connector revision ID")
            doc = string(r["document"], "document")
            if rid in ids or doc in self.by_file:
                raise ValueError("Duplicate connector revision or reused source document")
            ids.add(rid)
            label = string(r["versionLabel"], "version label")
            if not re.fullmatch("[0-9a-f]{64}", r["sha256"]):
                raise ValueError("Expected original SHA-256")
            edition, seen = r.get("sourceEditionDate"), r.get("observedAt")
            if edition is not None and date.fromisoformat(edition).isoformat() != edition:
                raise ValueError("Expected ISO edition date")
            if seen is not None and datetime.fromisoformat(seen).utcoffset() is None:
                raise ValueError("Expected observation time with offset")
            text = self.original(r)
            lines = text.splitlines(keepends=True)
            bounds = r["headerLines"]
            if (
                not isinstance(bounds, list)
                or len(bounds) != 2
                or any(type(i) is not int for i in bounds)
                or not 1 <= bounds[0] <= bounds[1] <= len(lines)
            ):
                raise ValueError("Invalid original header line range")
            lo = sum(map(len, lines[: bounds[0] - 1]))
            hi = lo + sum(map(len, lines[bounds[0] - 1 : bounds[1]]))
            if not text[lo:hi].strip():
                raise ValueError("Empty original header")
            entry = dict(
                document=doc,
                revisionId=rid,
                versionLabel=label,
                sha256=r["sha256"],
                sourceEditionDate=edition,
                observedAt=seen,
                source=r.get("sourceURI"),
            )
            if entry["source"] is not None:
                string(entry["source"], "original source")
            # Storage moves and re-observation do not change the connector's immutable edition.
            address = "version:" + stable_id([*self.scope, key, canonical, rid, r["sha256"], bounds])
            entry["address"] = address
            self.addresses[address] = key, entry, (lo, hi)
            self.by_file[doc] = key
            rows.append(entry)
        dated = all(r["sourceEditionDate"] is not None for r in rows)
        rows.sort(key=lambda r: (r["sourceEditionDate"] if dated else "", r["revisionId"]))
        self.series[key] = dict(
            seriesId=key,
            title=title,
            canonicalSource=canonical,
            order="sourceEditionDate ascending" if dated else "connector revision ID (lexical)",
            rows=rows,
        )
        self.by_title[title_key(title)].append(key)

    def list_versions(self, series_id=None, title=None, document=None, offset=0, limit=20, inventory_revision=None):
        if sum(v is not None for v in (series_id, title, document)) != 1:
            raise ValueError("Supply one series_id, literal title or document")
        if (offset or inventory_revision is not None) and inventory_revision != self.revision:
            raise ValueError("Use inventory_revision from the same listing")
        if document is not None:
            key = self.by_file.get(document)
            if key is None:
                if not self.path(document).is_file():
                    raise ValueError("Unknown library document")
                return dict(status="no_verified_series", document=document, coverage=NOTICE)
        elif title is not None:
            ids = self.by_title.get(title_key(title), [])
            if len(ids) != 1:
                return dict(
                    status="ambiguous_title" if ids else "no_verified_series",
                    title=title,
                    matches=[dict(seriesId=k, canonicalSource=self.series[k]["canonicalSource"]) for k in sorted(ids)],
                    coverage=NOTICE,
                )
            key = ids[0]
        else:
            key = series_id
            if key not in self.series:
                return dict(status="no_verified_series", seriesId=key, coverage=NOTICE)
        group = self.series[key]
        rows = group["rows"]
        if offset > len(rows):
            raise ValueError("Offset exceeds inventory length")
        # Refuse to attest a count if even an off-page source has been replaced or removed.
        for r in rows:
            self.original(r)
        end = min(offset + limit, len(rows))
        return dict(
            status="verified",
            libraryId=self.scope[0],
            connectorId=self.scope[1],
            **{k: v for k, v in group.items() if k != "rows"},
            indexedRevisions=len(rows),
            inventoryRevision=self.revision,
            coverage=NOTICE,
            revisions=[
                {k: r[k] for k in ("revisionId", "versionLabel", "sourceEditionDate", "observedAt", "address")}
                for r in rows[offset:end]
            ],
            nextOffset=end if end < len(rows) else None,
        )

    def open_version(self, address, start_char=None, max_chars=4096):
        if address not in self.addresses:
            raise ValueError("Unknown revision address in this library")
        key, row, (header_lo, header_hi) = self.addresses[address]
        text = self.original(row)
        lo = header_lo if start_char is None else start_char
        if lo >= len(text):
            raise ValueError("Character offset exceeds original text")
        hi = min(lo + max_chars, header_hi if start_char is None else len(text))
        return dict(
            seriesId=key,
            revision=row,
            startChar=lo,
            endChar=hi,
            text=text[lo:hi],
            nextChar=hi if hi < len(text) else None,
            totalChars=len(text),
        )


class EditionServer(Server):
    def __init__(self, inventory, ordinary=None):
        self.library = inventory
        self.ordinary = ordinary
        self.tools = {**(ordinary.tools if ordinary else {}), **TOOLS}
        self.initialized = self.ready = False

    def call(self, name, args):
        if self.ordinary and name in self.ordinary.tools:
            answer = self.ordinary.call(name, args)
            if name == "search_library":
                for hit in answer["documents"]:
                    key = self.library.by_file.get(hit["document"])
                    if key is not None:
                        hit["versionSeriesId"] = key
            return answer
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Unexpected tool arguments")
        for k, v in args.items():
            p = props[k]
            if p["type"] == "string":
                string(v, k)
            elif type(v) is not int or not p["minimum"] <= v <= p.get("maximum", 2**63 - 1):
                raise ValueError(f"Invalid {k}")
        return getattr(self.library, name)(**args)


def main():
    example = Path(__file__).with_name("example")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--originals", type=Path, default=example / "originals")
    cli.add_argument("--manifest", type=Path, default=example / "connector.json")
    cli.add_argument("--manifest-sha256", help="SHA-256 from the trusted connector configuration")
    cli.add_argument(
        "--with-search", action="store_true", help="Also serve the existing local hybrid passage/neighbor reader"
    )
    cli.add_argument("--cache", type=Path, help="Optional local embedding cache for --with-search")
    args = cli.parse_args()
    pin = args.manifest_sha256
    if pin is None and args.manifest.resolve() == (example / "connector.json").resolve():
        pin = (example / "connector.sha256").read_text().strip()
    if not pin:
        cli.error("supply the digest from the trusted connector using --manifest-sha256")
    inventory = Inventory(args.originals, args.manifest, pin)
    with ExitStack() as stack:
        ordinary = None
        if args.with_search:
            from demo.library_transfer.reader import DenseEncoder
            from demo.library_transfer.scoped.reader import ScopedLibrary
            from demo.library_transfer.service import RetrievalServer

            if any(p.is_symlink() for p in inventory.root.rglob("*")):
                raise ValueError("Symbolic source paths are unsupported")
            enc = stack.enter_context(DenseEncoder(args.cache))
            titles = {doc: {"title": inventory.series[k]["title"]} for doc, k in inventory.by_file.items()}
            lib = ScopedLibrary(inventory.root, enc, titles)
            stack.callback(lib.close)
            ordinary = RetrievalServer(lib, inventory.root, "nearby")
            stack.callback(ordinary.close)
        serve(EditionServer(inventory, ordinary))


if __name__ == "__main__":
    main()
