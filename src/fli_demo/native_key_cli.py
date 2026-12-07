"""Create, populate and query a local generation-pinned exact-key projection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from fli.errors import ApiError

from .native_key_records import NativePlan
from .native_key_store import KeyStore
from .section_mcp import Server, encoded, serve
from .table_lookup_mcp import LOOKUP


class KeyServer(Server):
    def __init__(self, store, agent):
        # The shared protocol provides initialization, discovery and read-only tool handling.
        self.library = store
        self.agent = agent
        self.initialized = False
        self.ready = False
        self.tools = {
            "lookup_rows": (
                "Find all rows matching a literal printed identifier. Keep leading zeros and use "
                "fiscal_year only when requested. Page through nextOffset with the original expected_result.",
                LOOKUP,
                ["field", "value"],
            )
        }

    def call(self, name, args):
        if (
            name != "lookup_rows"
            or not isinstance(args, dict)
            or set(args) - LOOKUP.keys()
            or not {"field", "value"} <= args.keys()
        ):
            raise ValueError("Invalid native exact lookup")
        try:
            return self.library.lookup(agent=self.agent, **args)
        except ApiError as err:
            raise ValueError(err.message) from err


def process(args, store):
    if args.action in ("sync", "put", "stage"):
        if args.originals is None and not args.allow_samples:
            raise ValueError("Supply --originals to verify the original bytes, or --allow-samples for a local preview")
        names = (
            [args.source]
            if args.action in ("put", "stage")
            else sorted(json.loads((args.native / "provenance/manifest.json").read_bytes())["originals"])
        )
        out = {}
        for name in names:
            plan = NativePlan.build(args.native, name, args.originals, allow_samples=args.allow_samples)
            doc = getattr(args, "document_id", None) or name
            if args.action == "stage":
                from .native_key_staging import StagedPublication

                out[doc] = StagedPublication(store, doc, plan).run(
                    expected_generation=args.expected_generation,
                    supersede=args.supersede,
                    batches=args.batches,
                    limit=args.batch_size,
                )
            else:
                out[doc] = store.publish(doc, plan, expected_generation=getattr(args, "expected_generation", None))
        return out
    if args.action == "retire":
        return {"retired": store.retire(args.document_id, expected_generation=args.expected_generation)}
    if args.action == "lookup":
        result = store.lookup(
            args.field,
            args.value,
            fiscal_year=args.fiscal_year,
            table=args.table,
            offset=args.offset,
            expected_result=args.expected_result,
            agent=args.agent,
        )
        return {**result, "localPointReads": dict(store.last_reads)}
    if args.action == "read":
        return store.resolve(json.loads(args.handle.read_bytes()), agent=args.agent)
    serve(KeyServer(store, args.agent))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--library", required=True)
    p.add_argument("--layout", choices=("per-key", "buckets256", "buckets4096"), default="per-key")
    cmds = p.add_subparsers(dest="action", required=True)
    create = cmds.add_parser("create")
    create.add_argument("--kind", choices=("shared", "personal"), default="shared")
    create.add_argument("--bound-agent")
    for op in ("sync", "put", "stage"):
        cmd = cmds.add_parser(op)
        cmd.add_argument("native", type=Path, help="Existing native importer output containing corpus/ and provenance/")
        cmd.add_argument("--originals", type=Path)
        cmd.add_argument(
            "--allow-samples",
            action="store_true",
            help="Allow published row selections. A partial table cannot prove all original matches.",
        )
        if op in ("put", "stage"):
            cmd.add_argument("source")
            cmd.add_argument("--document-id")
            cmd.add_argument("--expected-generation", type=int)
        if op == "stage":
            cmd.add_argument("--batches", type=int, help="Pause after this many durable batches")
            cmd.add_argument("--batch-size", type=int, default=80)
            cmd.add_argument("--supersede", action="store_true", help="Replace a known pending generation")
    remove = cmds.add_parser("retire")
    remove.add_argument("document_id")
    remove.add_argument("--expected-generation", type=int)
    q = cmds.add_parser("lookup")
    q.add_argument("field")
    q.add_argument("value")
    q.add_argument("--fiscal-year", type=int)
    q.add_argument("--table")
    q.add_argument("--offset", type=int, default=0)
    q.add_argument("--expected-result")
    read = cmds.add_parser("read")
    read.add_argument("handle", type=Path)
    for op in (q, read, cmds.add_parser("serve")):
        op.add_argument("--agent", required=True)
    a = p.parse_args()
    factory = KeyStore
    if a.layout != "per-key":
        from .native_key_buckets import BucketStore, SmallBucketStore

        factory = BucketStore if a.layout == "buckets256" else SmallBucketStore
    try:
        if a.action == "create":
            store = factory.create(a.store, a.library, kind=a.kind, bound_agent=a.bound_agent)
            store.close()
            return
        store = factory(a.store, a.library)
        try:
            out = process(a, store)
            if out is not None:
                print(encoded(out))
        finally:
            store.close()
    except (ValueError, ApiError, OSError, KeyError) as e:
        p.exit(2, f"{e}\n")


if __name__ == "__main__":
    main()
