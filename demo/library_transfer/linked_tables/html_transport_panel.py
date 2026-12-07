"""Compare the actual detailed and short-reference MCP transports on a locked neutral question panel."""

import argparse
import hashlib
import json
import statistics
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

from demo.library_transfer.reader.engine import tokens

from .html_mixed_replay import MixedClient, source_manifest
from .html_search import compact


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def setup(rpc):
    tools = rpc.request("tools/list")["tools"]
    return dict(
        sdk=tokens(compact(tools)) + tokens(rpc.instructions),
        wire=sum(r["requestWire"] + r["responseWire"] for r in rpc.receipts),
    )


def comparable(meta, text):
    return sha(compact(meta) + "\n" + text)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    corpus = a.panel / "corpus"
    questions = json.loads((a.panel / "neutral.json").read_text())
    a.out.mkdir(exist_ok=True)
    seal = dict(
        inputs=source_manifest(corpus),
        questions=sha((a.panel / "neutral.json").read_text()),
        program=sha(Path(__file__).read_text()),
        budget=900,
        eligible="Every neutral question in its registered named-file or whole-library scope. "
        "Compare texts, protocol tokens and all distinct navigation receipts, including extra pages.",
        serving={
            f: sha(Path(__file__).with_name(f).read_text())
            for f in ("html_compact.py", "html_mixed.py", "html_mixed_replay.py")
        },
    )
    lock = a.out / "freeze.json"
    if lock.exists():
        assert json.loads(lock.read_text()) == seal
    else:
        with lock.open("x") as f:
            json.dump(seal, f, indent=2)
    output = dict(freeze=sha(lock.read_text()), questions=len(questions), originals=len(seal["inputs"]), rows=[])
    with ExitStack() as clean:
        full = clean.enter_context(MixedClient(corpus, a.cache, full_tools=True))
        small = clean.enter_context(MixedClient(corpus, a.cache, full_tools=False))
        output["firstUse"] = dict(detailed=setup(full), compact=setup(small))
        for order, q in enumerate(questions):
            args = dict(query=q["question"], max_tokens=900)
            if q["scope"] == "active-file":
                args["document"] = q["document"]
            rec = {k: q[k] for k in ("id", "scope", "genre", "document")}
            calls = {}
            for label, rpc in (
                [("detailed", full), ("compact", small)] if order % 2 == 0 else [("compact", small), ("detailed", full)]
            ):
                t = perf_counter()
                data = rpc.call("search_library", **args)
                calls[label] = (data, rpc.last_display)
                rec[label] = dict(rpc.receipts[-1], ms=round((perf_counter() - t) * 1000, 3))
            expanded, _ = calls["detailed"]
            compressed, message = calls["compact"]
            assert expanded["route"] == compressed["route"]
            assert message.split("\n\nOpen\n", 1)[0] == expanded["evidence"]
            rec.update(evidenceSHA=sha(expanded["evidence"]), evidenceTokens=expanded["evidenceTokens"])
            unique = {}
            for hit in expanded["hits"]:
                for opt in hit["offers"]:
                    params = dict(
                        document=hit["document"],
                        revision=expanded["revisions"][hit["document"]],
                        handle=opt["handle"],
                        anchor_line=opt["anchorLine"],
                    )
                    unique[(hit["original"]["file"], opt["kind"], "L" + str(opt["anchorLine"]), opt["handle"])] = params
            destinations = defaultdict(set)
            for (doc, kind, location, _), params in unique.items():
                response = full.call("open_evidence", **params)
                text = response.pop("evidence")
                destinations[doc, kind, location].add(comparable(response, text))
            options = list(compressed["openings"])
            pages = 0
            opened = 0
            seen = defaultdict(set)
            while options:
                x = options.pop(0)
                response = small.call("open_result", ref=x["ref"])
                if x["kind"] == "more":
                    options.extend(response["openings"])
                    pages += 1
                    continue
                k = (x["document"], x["kind"], x["location"])
                text = small.last_display.rsplit("\nOriginal: ", 1)[0]
                match = comparable(response, text)
                assert match in destinations[k], (q["id"], k)
                seen[k].add(match)
                opened += 1
            assert seen == destinations, q["id"]
            rec.update(rawUniqueActions=len(unique), compactActionsReopened=opened, extraMenuPages=pages)
            output["rows"].append(rec)

    def group(rows):
        return dict(
            queries=len(rows),
            equalEvidence=len(rows),
            reopened=sum(r["compactActionsReopened"] for r in rows),
            extraPages=sum(r["extraMenuPages"] for r in rows),
            **{
                what: dict(
                    meanToolText=statistics.mean(r[what]["sdkText"] for r in rows),
                    meanRequestAndReplyWire=statistics.mean(
                        r[what]["requestWire"] + r[what]["responseWire"] for r in rows
                    ),
                    medianLocalRpcMs=statistics.median(r[what]["ms"] for r in rows),
                )
                for what in ("detailed", "compact")
            },
        )

    output["summary"] = {
        "all": group(output["rows"]),
        **{g: group([r for r in output["rows"] if r["genre"] == g]) for g in {r["genre"] for r in output["rows"]}},
    }
    with (a.out / "replay.json").open("x") as f:
        json.dump(output, f, indent=2)
    print(output["summary"], flush=True)


if __name__ == "__main__":
    main()
