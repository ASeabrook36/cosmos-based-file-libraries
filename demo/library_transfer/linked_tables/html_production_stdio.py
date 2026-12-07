"""Reopen the 16 public files and four original-format examples over real compact MCP stdio."""

import argparse
import hashlib
import json
from contextlib import ExitStack
from pathlib import Path

from demo.library_transfer.compact_usability import product as native

from .html_mixed_replay import MixedClient
from .html_search import compact


def select(options, wanted, document):
    matches = [x for x in options if x["document"] == document]
    return next((x for x in matches if x["kind"] == wanted), matches[0])


def normalized(value, prefix):
    return value.replace(prefix + ".", "SESSION.")


def probe(root, cache, questions, budget):
    rows = []
    with ExitStack() as stack:
        pair = []
        for build in ("frozen", "production"):
            client = MixedClient(root, cache, full_tools=False)
            if build == "production":
                client.command[2] = "demo.library_transfer.linked_tables.html_production"
            pair.append(stack.enter_context(client))
        for key, question, source, active, kind in questions:
            opened = []
            for client in pair:
                params = dict(query=question, max_tokens=budget)
                if active:
                    params["document"] = source
                lookup = client.call("search_library", **params)
                offer = select(lookup["openings"], kind, source)
                assert offer["kind"] == kind
                prefix = offer["ref"].split(".")[0]
                initial = normalized(client.last_display, prefix)
                options = {"ref": offer["ref"]}
                if kind == "worksheet":
                    options["cell"] = "C7"
                data = client.call("open_result", **options)
                opened.append((initial, normalized(client.last_display, prefix), normalized(compact(data), prefix)))
            assert opened[0] == opened[1]
            source_hash = hashlib.sha256((root / source).read_bytes()).hexdigest()
            assert source_hash in opened[0][2]
            rows.append(
                dict(
                    id=key,
                    document=source,
                    acceptedOriginalSHA256=source_hash,
                    kind=kind,
                    initialSDKTextSHA256=hashlib.sha256(opened[0][0].encode()).hexdigest(),
                    openedSDKTextSHA256=hashlib.sha256(opened[0][1].encode()).hexdigest(),
                    nativeBindingsSHA256=hashlib.sha256(opened[0][2].encode()).hexdigest(),
                )
            )
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--linked", type=Path, required=True)
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    qs = native.study.read(native.OUT / "selection.json")["rows"]
    examples = native.study.read(native.OUT.parent / "html-original-mixed-replay.json")["examples"]
    tasks = dict(
        manual=("libunistring_21.html", "linked pair"),
        worksheet=("seed-intake.xlsx", "worksheet"),
        word=("breakdown.docx", "table"),
        prose=("pg7256.txt", "nearby"),
    )
    public = [
        (q["id"], q["question"], q["original"], True, "HTML prose" if q["original"].endswith(".html") else "nearby")
        for q in qs
    ]
    linked = [(key, examples[key]["query"], doc, False, kind) for key, (doc, kind) in tasks.items()]
    result = dict(
        method="Two separate real stdio readers. Canonicalize only session-local reference prefixes, then "
        "verify actual compact search text, original reopen text and its entire source receipt.",
        public=probe(native.OUT / "originals", args.cache, public, 440),
        linked=probe(args.linked, args.cache, linked, 900),
    )
    assert len(result["public"]) == 16 and len(result["linked"]) == 4
    if args.output.exists():
        assert json.loads(args.output.read_text()) == result
    else:
        with args.output.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    print("Verified all 20 actual original reopens over stdio.", flush=True)


if __name__ == "__main__":
    main()
