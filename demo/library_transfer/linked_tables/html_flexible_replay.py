"""Verify alternate in-region reads against actual source receipts and measure the additional menu."""

from collections import Counter
from pathlib import Path

from demo.library_transfer.compact_usability import product as p
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from .html_compact import CompactMixed
from .html_flexible import FlexibleCompact
from .html_mixed_replay import MixedClient
from .html_production import production_server


def signature(reply):
    return study.qc.digest(p.compact(reply).encode())


def offers(api, initial):
    shown = list(initial["structuredContent"]["openings"])
    for opt in shown:
        if opt["kind"] == "more":
            shown.extend(p.request(api, "open_result", {"ref": opt["ref"]})["structuredContent"]["openings"])
    return shown


def main():
    _, qs = study.verify_seal(p.OUT)
    failed = study.read(p.OUT / "real-server-error-replay.json")
    valid = {
        v["id"]: v
        for v in failed["rows"]
        if v["unmodifiedServerOutcome"] == "successful original read outside matched actions"
    }
    overrides, menus = [], []
    with DenseEncoder(p.CACHE) as enc:
        for q in qs.values():
            with production_server(p.OUT / "originals", enc, [q["original"]]) as reader:
                reader.ready = reader.initialized = True
                compact, flex = CompactMixed(reader), FlexibleCompact(reader)
                for s in (compact, flex):
                    s.prefix = "REPLAY123"
                    s.initialized = s.ready = True
                args = dict(query=q["question"], document=q["original"], max_tokens=440)
                old, new = (p.request(s, "search_library", args) for s in (compact, flex))
                source = old["content"][0]["text"].split("\n\nOpen\n", 1)[0]
                assert new["content"][0]["text"].split("\n\nOpen\n", 1)[0] == source == q["canonicalOpening"]
                initial_refs = offers(flex, new)
                menus.append(
                    dict(
                        id=q["id"],
                        short=tokens(old["content"][0]["text"]),
                        flexible=tokens(new["content"][0]["text"]),
                        oldSchema=tokens(p.compact(compact.tool_list())),
                        newSchema=tokens(p.compact(flex.tool_list())),
                    )
                )
                if not (row := valid.get(q["id"])):
                    continue
                x = row["args"]
                possible = [
                    o
                    for o in initial_refs
                    if o["kind"] in ("nearby", "section", "table")
                    and all(flex.refs[o["ref"]][1][k] == x[k] for k in ("handle", "document", "revision"))
                ]
                chosen = min(possible, key=lambda o: abs(flex.refs[o["ref"]][1]["anchor_line"] - x["anchor_line"]))
                ref = chosen["ref"]
                bound = flex.refs[ref][1]
                original_default = p.request(flex, "open_result", dict(ref=ref, max_tokens=x["max_tokens"]))
                alt = p.request(
                    flex, "open_result", dict(ref=ref, anchor_line=x["anchor_line"], max_tokens=x["max_tokens"])
                )
                expect = row["originalRead"]
                assert signature(alt["structuredContent"]) == signature(
                    {k: v for k, v in expect.items() if k != "evidence"}
                )
                assert alt["content"][0]["text"] == expect["evidence"] + "\nOriginal: " + flex.native_locations(expect)
                assert p.request(flex, "open_result", dict(ref=ref, max_tokens=x["max_tokens"])) == original_default
                overrides.append(
                    dict(
                        id=q["id"],
                        file=q["original"],
                        originalSHA256=q["sourceSHA256"],
                        kind=chosen["kind"],
                        requested=x["anchor_line"],
                        displayed=bound["anchor_line"],
                        handle=x["handle"],
                        ranges=expect["ranges"],
                        binding=signature(alt["structuredContent"]),
                        defaultRestored=True,
                    )
                )
            if q["id"] in valid:
                real = MixedClient(p.OUT / "originals", p.CACHE, [q["original"]], full_tools=False)
                real.command[2] = "demo.library_transfer.linked_tables.html_flexible"
                with real:
                    start = real.call("search_library", **args)
                    options = start["openings"][:]
                    for opt in options:
                        if opt["kind"] == "more":
                            options.extend(real.call("open_result", ref=opt["ref"])["openings"])
                    slot = next(
                        o
                        for o in options
                        if (o["kind"], o["document"], o["location"])
                        == (chosen["kind"], chosen["document"], chosen["location"])
                    )
                    got = real.call(
                        "open_result", ref=slot["ref"], anchor_line=x["anchor_line"], max_tokens=x["max_tokens"]
                    )
                    assert signature(got) == overrides[-1]["binding"]
                    assert real.last_display == alt["content"][0]["text"]
                    assert q["sourceSHA256"] == got["original"]["revision"]
                    overrides[-1]["realStdioVerified"] = True
    report = dict(
        method="Compare the two compact handlers using the same original queries, active files, source allowance "
        "and fixed test session prefix. Replay all valid alternate line requests issued by the native models "
        "through actual compact stdio and compare native provenance, ranges, exact evidence and the default "
        "source read after the override. The source request evidence was retained before extending the interface.",
        base=study.filehash(p.OUT / "real-server-error-replay.json"),
        code=study.filehash(Path(__file__).with_name("html_flexible.py")),
        counts=dict(Counter(x["kind"] for x in overrides)),
        matches=overrides,
        menus=menus,
    )
    study.write_once(p.OUT / "flexible-source-replay.json", report)
    print(
        "All",
        len(overrides),
        "original native alternate-line requests matched over real stdio; verified",
        len(menus),
        "menus.",
        flush=True,
    )


if __name__ == "__main__":
    main()
