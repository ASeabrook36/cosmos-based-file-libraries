"""Compare complete model-visible responses for ordinary and original-grid table search at equal opening allowances."""

import argparse
import json
import re
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from statistics import mean

import native_financial_rows as trial
import numeric_table_opportunity as original
import study

from demo.library_transfer.eval.service_parity import client
from demo.library_transfer.mcp_display import GUIDE, AgentView, normalize
from demo.library_transfer.reader.engine import tokens
from fli_demo.section_mcp import encoded

OUT = study.root_for("financial-wire-budget")
LIMITS = (240, 400, 700)
SOURCE_LIMITS = (48, 64, 80, 96, 120, 144, 160, 192, 224, 256, 300, 352, 400, 480, 560, 640, 700, 900)


def protocol():
    record = dict(
        sourceLocks={k: study.filehash(study.root_for(k) / "freeze.json") for k in ["native-financial-rows"]},
        serviceSHA256=study.filehash(study.TRIAL / "service.py"),
        hostSHA256=study.filehash(study.TRIAL / "mcp_display.py"),
        rowSHA256=study.filehash(study.TRIAL / "eval" / "financial_table_service.py"),
        sourceTokenCandidates=SOURCE_LIMITS,
        actualVisibleTokenLimits=LIMITS,
        arms=["nearby", "nearby_with_row_citations", "table_first", "table_rows"],
        instruction=(
            "Obtain the real MCP result for each candidate. Choose the complete nonempty response with the most "
            "original evidence tokens that fits the actual model-visible message cap; ties favor larger requested "
            "source allowance. Compact first-use includes the common GUIDE, a newline and the encoded compact result. "
            "Raw first-use is the exact content text. The shared MCP tool declarations are outside this per-return cap."
        ),
        tableFirst=(
            "If the complete literal original table fits the requested source cap, return it as an ordinary original "
            "MCP evidence packet without row handles; else use the actual named-file raw_multiscale MCP result."
        ),
        outcomes=(
            "Check both original operands and the relevant original date/category labels, also all header cells as "
            "a stricter sensitivity. A citation menu is counted separately and cannot establish unseen evidence."
        ),
    )
    study.write_once(OUT / "protocol.json", json.loads(json.dumps(record)))


def measured(data):
    host = AgentView()
    view = host.render(data)
    assert normalize(host.expand(view)) == normalize(data) and view["evidence"] == data["evidence"]
    raw, compact = encoded(data), GUIDE + "\n" + encoded(view)
    return dict(
        raw=dict(visibleTokens=tokens(raw), visibleSHA256=study.qc.digest(raw.encode())),
        compact=dict(visibleTokens=tokens(compact), visibleSHA256=study.qc.digest(compact.encode())),
    )


def capture():
    protocol()
    native = study.root_for("native-financial-rows")
    design, qs = study.verify_seal(native)
    corpus = study.ROOT / design["fixture"] / "corpus"
    cache = Path("/private/tmp/library-typed-original-20261206.sqlite")
    all_rows = []
    choice = []
    opened = 0
    with ExitStack() as stack:
        ipc = {s: stack.enter_context(client(corpus, s, cache)) for s in ["nearby", "source_context", "raw_multiscale"]}

        def get(strategy, name, q, doc, source_cap):
            result = ipc[strategy](name, dict(query=q["question"], document=doc, max_tokens=source_cap))
            nonlocal opened
            opened += 1
            if result.get("isError"):
                assert name == "search_table_rows" and "headers and a data row" in result["content"][0]["text"]
                return None
            d = result["structuredContent"]
            assert (
                encoded(d) == result["content"][0]["text"]
                and tokens(d["evidence"]) == d["evidenceTokens"] <= source_cap
            )
            return d

        for qid, q in qs.items():
            doc = q["table_first900"]["sources"][0]["document"]
            ceiling = get("source_context", "search_table_rows", q, doc, 900)
            assert ceiling["evidence"] == q["table_first900"]["text"]
            whole = {k: ceiling[k] for k in ["evidence", "documents", "evidenceTokens"]}
            entries = defaultdict(list)
            for source_cap in SOURCE_LIMITS:
                bare = get("nearby", "search_library", q, doc, source_cap)
                rich = get("source_context", "search_library", q, doc, source_cap)
                assert bare["evidence"] == rich["evidence"]
                ranked = get("source_context", "search_table_rows", q, doc, source_cap)
                control = whole
                if whole["evidenceTokens"] > source_cap:
                    control = get("raw_multiscale", "search_library", q, doc, source_cap)
                if source_cap in (160, 900):
                    assert control["evidence"] == q[f"table_first{source_cap}"]["text"]
                arms = dict(nearby=bare, nearby_with_row_citations=rich, table_first=control, table_rows=ranked)
                for arm, d in arms.items():
                    if d is None or not d["evidence"]:
                        all_rows.append(dict(id=qid, arm=arm, sourceCap=source_cap, empty=True))
                        continue
                    sizes = measured(d)
                    info = dict(
                        id=qid,
                        arm=arm,
                        sourceCap=source_cap,
                        sourceTokens=d["evidenceTokens"],
                        wire=sizes,
                        citations=len(d.get("tableCitations", [])),
                        evidenceSHA256=study.qc.digest(d["evidence"].encode()),
                    )
                    all_rows.append(info)
                    for renderer in sizes:
                        for limit in LIMITS:
                            if sizes[renderer]["visibleTokens"] <= limit:
                                entries[arm, renderer, limit].append((d["evidenceTokens"], source_cap, d, info))
            for arm in arms:
                for renderer in ("raw", "compact"):
                    for limit in LIMITS:
                        xs = entries[arm, renderer, limit]
                        record = dict(id=qid, arm=arm, renderer=renderer, limit=limit)
                        if xs:
                            _, _, d, info = max(xs, key=lambda x: (x[0], x[1]))
                            record.update(
                                evidence=d["evidence"],
                                citations=info["citations"],
                                sourceCap=info["sourceCap"],
                                sourceTokens=d["evidenceTokens"],
                                **info["wire"][renderer],
                            )
                        choice.append(record)
    study.write_once(
        OUT / "capture.json",
        dict(
            protocolSHA256=study.filehash(OUT / "protocol.json"),
            stdioCalls=opened,
            candidates=all_rows,
            selected=choice,
        ),
    )
    print("sealed", opened, "stdio calls,", len(choice), "selected cells", flush=True)


def visible_cells(evidence, doc, text, grid, spans):
    if not evidence:
        return set()
    if evidence.startswith(f"[{doc}, original rows;"):
        shown = set()
        for item in evidence.splitlines()[1:]:
            m = re.fullmatch(r"R(\d+) \| (.*)", item)
            assert m is not None
            r = int(m[1]) - 1
            values = m[2].split(" | ")
            assert values[: len(grid[r])] == grid[r] and all(not v for v in values[len(grid[r]) :])
            shown.update((r, c) for c, v in enumerate(grid[r]) if v)
        return shown
    headers = list(re.finditer(r"^\[" + re.escape(doc) + r":L(\d+)-L(\d+)\]$", evidence, re.M))
    assert headers and headers[0].start() == 0
    intervals = []
    for index, header in enumerate(headers):
        lo, hi = map(int, header.groups())
        finish = headers[index + 1].start() if index + 1 < len(headers) else len(evidence)
        parts = evidence[header.end() : finish].strip("\n").splitlines()
        # The packer can wrap a single long source line over several displayed lines.
        # Match each fragment in its reported physical order before accepting the coordinates.
        prior = lo
        position = 0
        for slot, part in enumerate(parts):
            candidates = [lo] if not slot else range(prior, hi + 1)
            found = None
            for n in candidates:
                start = text[n - 1].find(part, position if n == prior else 0)
                if start >= 0:
                    found = n, start
                    break
            assert found is not None, (doc, lo, hi, part)
            prior, start = found
            position = start + len(part)
            intervals.append(dict(start_line=prior, start_char=start, end_char=position))
        assert prior == hi, (doc, lo, hi, prior)
    return {k for k in spans if grid[k[0]][k[1]] and original.displayed(k, spans, intervals)}


def score():
    captured = study.read(OUT / "capture.json")
    assert captured["protocolSHA256"] == study.filehash(OUT / "protocol.json")
    assert study.filehash(trial.ORIGINAL) == original.SOURCE_SHA
    native = study.root_for("native-financial-rows")
    design, _ = study.verify_seal(native)
    fixture = study.ROOT / design["fixture"]
    subjects = {x["id"]: x for x in study.read(fixture / "sample.json")["rows"]}
    upstream = {x["table"]["uid"]: x for x in json.loads(trial.ORIGINAL.read_bytes())}
    coordinates = {
        x["id"]: x["zeroBasedSourceCells"]
        for records in [
            study.root_for("numeric-table-opportunity") / "source-opportunity.json",
            study.root_for("typed-table-percent") / "coordinate-oracle.json",
        ]
        for x in study.read(records)["questions"]
    }
    results = []
    for c in captured["selected"]:
        sub = subjects[c["id"]]
        doc = sub["document"]
        assert study.filehash(fixture / "corpus" / doc) == sub["sourceSHA256"]
        text = (fixture / "corpus" / doc).read_text().splitlines()
        grid, spans, original_lines = original.source_grid(upstream[sub["upstream"]]["table"]["table"])
        assert text[1 : len(grid) + 1] == original_lines
        head = original.heading_count(grid)
        operands = {tuple(k) for k in coordinates[c["id"]]}
        cols = {col for _, col in operands} | {0}
        relevant = operands | {(r, 0) for r, _ in operands}
        all_heads = set()
        for r in range(head):
            valued = [col for col, v in enumerate(grid[r]) if v]
            relevant.update((r, col) for col in valued if col in cols or len(valued) == 1)
            all_heads.update((r, col) for col in valued)
        shown = visible_cells(c.get("evidence", ""), doc, text, grid, spans)
        results.append(
            dict(
                **{k: v for k, v in c.items() if k != "evidence"},
                operands=operands <= shown,
                relevant=relevant <= shown,
                allHeaders=relevant | all_heads <= shown,
                visibleCells=len(shown),
            )
        )
    summaries = []
    groups = defaultdict(list)
    for r in results:
        groups[r["limit"], r["renderer"], r["arm"]].append(r)
    for (limit, renderer, arm), rs in sorted(groups.items()):
        summaries.append(
            dict(
                limit=limit,
                renderer=renderer,
                arm=arm,
                n=len(rs),
                empty=sum("sourceCap" not in x for x in rs),
                noCitationMenu=sum(not x.get("citations") for x in rs),
                sourceTokens=mean(x.get("sourceTokens", 0) for x in rs),
                visibleTokens=mean(x.get("visibleTokens", 0) for x in rs),
                operands=sum(x["operands"] for x in rs),
                relevant=sum(x["relevant"] for x in rs),
                allHeaders=sum(x["allHeaders"] for x in rs),
                visibleCells=mean(x["visibleCells"] for x in rs),
            )
        )
    study.write_once(
        OUT / "score.json",
        dict(captureSHA256=study.filehash(OUT / "capture.json"), summaries=summaries, rows=results),
    )
    for s in summaries:
        print(s["limit"], s["renderer"], s["arm"], s["relevant"], s["empty"], round(s["sourceTokens"], 1))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["capture", "score"])
    if p.parse_args().operation == "capture":
        capture()
    else:
        score()
