"""Freeze and compare two table search algorithms with matched table citations and a 240-token first tool response."""

import argparse
import re
import sys
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import study, supplement
from demo.library_transfer.eval.service_parity import client
from demo.library_transfer.mcp_display import GUIDE, AgentView, normalize
from demo.library_transfer.reader.engine import tokens
from fli_demo.section_mcp import encoded

# Older receipt-format helpers import their local peers by filename.
sys.path.insert(0, str(study.HERE))
import financial_wire_budget as wire  # noqa: E402
import native_financial_rows as trial  # noqa: E402
from paired_resource_costs import estimate  # noqa: E402

from demo.library_transfer.analysis import paired  # noqa: E402

STAGE = "native-financial-wire240"
OUT = study.root_for(STAGE)
BASE, ROWS = "table_first", "ranked_rows"
ARMS = [BASE, ROWS]
CAP = 240
INSTRUCTION = (
    trial.INSTRUCTION.replace(
        "File and line citations or R-number citations are accepted.",
        "You may cite file lines, original row numbers or a table citation handle from the tool response.",
    )
    + " The supplied text is the complete first response from the library tool. Use only evidence actually shown."
)
RULES = trial.RULES + (
    "\nThe evaluator has replaced valid table citation handles in candidate answers with the equivalent source line "
    "citations. These carry the same evidentiary weight as explicitly cited lines. The neutral source shows only "
    "original cells or passage fragments visible to the answerer; never supply missing facts from a reference answer."
)


def excerpts(evidence, doc, lines):
    if not evidence:
        return []
    if evidence.startswith(f"[{doc}, original rows;"):
        result = []
        for part in evidence.splitlines()[1:]:
            m = re.fullmatch(r"R(\d+) \| (.*)", part)
            assert m
            n = int(m[1]) + 1
            values = m[2].split(" | ")
            cells = lines[n - 1][2:-2].split(" | ")
            assert values[: len(cells)] == cells and all(not s for s in values[len(cells) :])
            result.append((n, 0, len(lines[n - 1])))
        return result
    result = []
    heads = list(re.finditer(r"^\[" + re.escape(doc) + r":L(\d+)-L(\d+)\]$", evidence, re.M))
    assert heads and heads[0].start() == 0
    for i, h in enumerate(heads):
        lo, hi = map(int, h.groups())
        stop = heads[i + 1].start() if i + 1 < len(heads) else len(evidence)
        n, offset = lo, 0
        for slot, part in enumerate(evidence[h.end() : stop].strip("\n").splitlines()):
            for ln in [lo] if not slot else range(n, hi + 1):
                a = lines[ln - 1].find(part, offset if n == ln else 0)
                if a >= 0:
                    n, offset = ln, a + len(part)
                    result.append((ln, a, offset))
                    break
            else:
                raise ValueError("Original source fragment could not be rebound")
        assert n == hi
    return result


def neutral_source(spans, doc, lines, body_end):
    by_line = defaultdict(list)
    for n, a, b in spans:
        by_line[n].append((a, b))
    neutral = []
    for n, ranges in sorted(by_line.items()):
        row = lines[n - 1]
        label = f"[{doc}:L{n}]"
        if 2 <= n <= body_end:
            visible = []
            start = 2
            for c, cell in enumerate(row[2:-2].split(" | "), 1):
                finish = start + len(cell)
                if cell:
                    for a, b in ranges:
                        if a <= start and finish <= b:
                            visible.append(f"C{c}={cell}")
                            break
                        if a < finish and start < b:
                            visible.append(row[max(start, a) : min(finish, b)])
                start = finish + 3
            if visible:
                neutral.append(f"{label} R{n - 1} " + " | ".join(visible))
        else:
            neutral.append(f"{label} " + " ".join(row[a:b] for a, b in ranges))
    return "\n".join(neutral)


def neutral_answer(raw, aliases):
    def expand(m):
        row = aliases.get(m[0])
        if row is None:
            return m[0]
        return "[" + ", ".join(f"{row['document']}:L{n}" for n in row["lines"]) + "]"

    return re.sub(r"\bt[1-9]\d*\b", expand, raw)


def packet(evidence, common, spans, handles):
    lines = {n for n, _, _ in spans}
    data = {k: evidence[k] for k in ("evidence", "evidenceTokens", "documents")}
    if not data["documents"]:
        data["documents"] = common["documents"]
    data["headerSource"] = common["headerSource"]
    offers = [v for v in handles if v["rowLine"] in lines]
    if offers:
        data["tableCitations"] = offers
    host = AgentView()
    view = host.render(data)
    assert normalize(host.expand(view)) == normalize(data)
    text = GUIDE + "\n" + encoded(view)
    aliases = {}
    members = {h["citation"]: h for h in offers}
    for alias, key in host.citations.items():
        record = members[key]
        aliases[alias] = dict(
            document=record["document"],
            lines=[*record.get("headerLines", [record["headerLine"]]), record["rowLine"]],
            citation=key,
            revision=common["documents"][0]["revision"],
        )
    return dict(
        text=text, tokens=tokens(text), aliases=aliases, originalResponse=data, sourceTokens=data["evidenceTokens"]
    )


def freeze():
    prior = study.root_for("native-financial-rows")
    d, qs = study.verify_seal(prior)
    fixture = study.ROOT / d["fixture"]
    corpus = fixture / "corpus"
    receipt = OUT / "source-protocol.json"
    study.write_once(
        receipt,
        dict(
            referenceFreeze=study.filehash(prior / "freeze.json"),
            priorWireCapture=study.filehash(wire.OUT / "capture.json"),
            test="Prospective comparison of new answer sessions on the same 24 previously tested source questions.",
            serving="One original scoped source file and a shared map of source-bound row/header citations for both.",
            controls="Return the complete table when it fits the source cap, otherwise multiscale search.",
            challenger="Return the complete table when it fits requested source cap, otherwise ranked original rows.",
            selector="Maximize actual evidence tokens among complete common first-use payloads fitting 240 tokens; "
            "ties favor larger source allowance. Match metadata and ordering. Return empty evidence if none fit.",
            sourceCaps=list(wire.SOURCE_LIMITS),
            cap=CAP,
            guide=GUIDE,
            arms=ARMS,
            scoring="Both sides may cite file lines, R-locations or handles. Resolve offered aliases to original "
            "headers and rows. Grade identical canonical layouts containing only visible source material.",
            analyses=[
                "all 24 source groups",
                "both arithmetic families",
                "model tiers",
                "identical payload sensitivity",
            ],
            quota="Run only under included supplemental per-attempt metering.",
            implementation={
                k: study.filehash(study.TRIAL / k)
                for k in ("service.py", "citations.py", "mcp_display.py", "eval/financial_table_service.py")
            },
        ),
    )
    cache = Path("/private/tmp/library-typed-original-20261206.sqlite")
    rows = []
    opens = {}
    with ExitStack() as stack:
        table = stack.enter_context(client(corpus, "source_context", cache))
        raw = stack.enter_context(client(corpus, "raw_multiscale", cache))
        for q in qs.values():
            doc = q["table_first900"]["sources"][0]["document"]
            lines = (corpus / doc).read_text().splitlines()
            revision = study.filehash(corpus / doc)
            call_args = dict(query=q["question"], document=doc)
            ceiling = table("search_table_rows", {**call_args, "max_tokens": 900})["structuredContent"]
            assert ceiling["documents"] == [dict(document=doc, revision=revision)]
            assert ceiling["evidence"] == q["table_first900"]["text"]
            end = max(n for n, _, _ in excerpts(ceiling["evidence"], doc, lines))
            offers = ceiling["tableCitations"]
            choices = defaultdict(list)
            for cap in wire.SOURCE_LIMITS:
                if ceiling["evidenceTokens"] <= cap:
                    items = {a: ceiling for a in ARMS}
                else:
                    r = table("search_table_rows", {**call_args, "max_tokens": cap})
                    ctl = raw("search_library", {**call_args, "max_tokens": cap})
                    assert not ctl["isError"]
                    items = {BASE: ctl["structuredContent"]}
                    if not r["isError"]:
                        items[ROWS] = r["structuredContent"]
                    else:
                        assert "headers and a data row" in r["content"][0]["text"]
                for arm, v in items.items():
                    spans = excerpts(v["evidence"], doc, lines)
                    if not spans:
                        continue
                    p = packet(v, ceiling, spans, offers)
                    if p["tokens"] <= CAP:
                        p["sourceCap"] = cap
                        p["neutralEvidence"] = neutral_source(spans, doc, lines, end)
                        p["literalSpans"] = sorted(set(spans))
                        choices[arm].append(p)
            row = {k: q[k] for k in ("id", "question", "genre", "kind")}
            for arm in ARMS:
                if choices[arm]:
                    chosen = max(choices[arm], key=lambda p: (p["sourceTokens"], p["sourceCap"]))
                else:
                    chosen = packet(dict(evidence="", evidenceTokens=0, documents=[]), ceiling, [], offers)
                    chosen.update(sourceCap=0, neutralEvidence="", literalSpans=[])
                assert chosen["tokens"] <= CAP
                for alias, target in chosen["aliases"].items():
                    key = target["citation"]
                    if key not in opens:
                        natural = table("open_table_citation", {"citation": key})["structuredContent"]
                        expected = "\n\n".join(f"[{doc}:L{n}-L{n}]\n{lines[n - 1]}" for n in target["lines"])
                        assert natural["evidence"] == expected and natural["documents"] == ceiling["documents"]
                        opens[key] = dict(**target, reopenedSHA256=study.qc.digest(expected.encode()))
                    assert opens[key]["lines"] == target["lines"]
                    assert (
                        neutral_answer(alias, chosen["aliases"])
                        == "[" + ", ".join(f"{doc}:L{n}" for n in target["lines"]) + "]"
                    )
                row[arm] = chosen
            rows.append(row)
    protocol_receipts = OUT / "reopened.json"
    study.write_once(protocol_receipts, opens)
    args = SimpleNamespace(
        stage=STAGE,
        arms=ARMS,
        cap=CAP,
        reuse_baselines=None,
        seal_file=[
            Path(__file__),
            receipt,
            protocol_receipts,
            study.TRIAL / "mcp_display.py",
            wire.OUT / "protocol.json",
        ],
    )
    with patch.object(study.native, "INSTRUCTION", INSTRUCTION), patch.object(study, "RULES", RULES):
        study.design(args, OUT, fixture)
    study.write_once(OUT / "packets.json", rows)
    study.write_once(
        OUT / "freeze.json",
        dict(designSHA256=study.filehash(OUT / "design.json"), packetsSHA256=study.filehash(OUT / "packets.json")),
    )
    study.verify_seal(OUT)
    print(
        "Frozen",
        len(rows),
        "questions,",
        len(opens),
        "distinct source-verified permanent citations,",
        sum(r[BASE]["text"] == r[ROWS]["text"] for r in rows),
        "identical openings.",
        flush=True,
    )


def grade_evidence(answer, q):
    v = q[answer["arm"]]
    assert study.qc.digest(study.native.prompt(q["question"], v["text"]).encode()) == answer["promptSHA256"]
    # grades() loads answers.json independently. Canonicalizing the in-memory candidate changes only the blind card.
    answer["answer"] = neutral_answer(answer["answer"], v["aliases"])
    return v["neutralEvidence"]


def run_metered(workers=4):
    design, _ = study.verify_seal(OUT)
    assert design["instructions"] == INSTRUCTION and design["grading"] == RULES
    with (
        study.context(OUT, STAGE),
        patch.object(study.native, "INSTRUCTION", INSTRUCTION),
        patch.object(study, "RULES", RULES),
        supplement.metered(OUT, OUT / "freeze.json", design["quotaGuardPercent"]),
    ):
        if not (OUT / "answers.json").exists():
            study.answers(OUT, STAGE, True, workers)
        study.answers(OUT, STAGE, False, workers)
        if not (OUT / "reviews.json").exists():
            study.grades(OUT, True, workers, visible_evidence=grade_evidence)
        study.grades(OUT, False, workers, visible_evidence=grade_evidence)
    report()


def report():
    design, qs = study.verify_seal(OUT)
    sample = study.read(study.ROOT / design["fixture"] / "sample.json")["rows"]
    sources = {p["id"]: p["document"] for p in sample}
    genres = {i: q["genre"] for i, q in qs.items()}
    answers = {(z["tier"], z["id"], z["arm"]): z for z in study.read(OUT / "answers.json")}
    episodes = defaultdict(dict)
    for grade in study.read(OUT / "reviews.json")["rows"]:
        t, i, arm = (grade[k] for k in ("tier", "id", "arm"))
        v = qs[i][arm]
        episodes[t, i][arm] = {
            **answers[t, i, arm],
            **grade,
            "genre": genres[i],
            "followupCalls": 0,
            "sourceTokens": v["sourceTokens"],
            "toolTokens": v["tokens"],
            "menus": len(v["aliases"]),
        }
    cohorts = {}
    for label, selected in [
        ("all", episodes),
        *[
            (genre, {k: v for k, v in episodes.items() if genres[k[1]] == genre})
            for genre in sorted(set(genres.values()))
        ],
        *[(t, {k: v for k, v in episodes.items() if t == k[0]}) for t in design["models"]],
        *[
            (
                ("identical" if eq else "different"),
                {k: v for k, v in episodes.items() if (qs[k[1]][ROWS]["text"] == qs[k[1]][BASE]["text"]) == eq},
            )
            for eq in [True, False]
        ],
    ]:
        if not selected:
            continue
        stats = {}
        for arm in ARMS:
            vs = [v[arm] for v in selected.values()]
            stats[arm] = dict(
                n=len(vs),
                supported=sum(s["supported"] for s in vs),
                correct=sum(s["correct"] for s in vs),
                meanToolTokens=mean(s["toolTokens"] for s in vs),
                meanSourceTokens=mean(s["sourceTokens"] for s in vs),
                meanFullTokens=mean(s["usage"]["input_tokens"] + s["usage"]["output_tokens"] for s in vs),
                medianSeconds=median(s["elapsedMs"] for s in vs) / 1000,
            )
        cohorts[label] = dict(arms=stats, contrast=paired(selected, BASE, ROWS, sources))
    costs = estimate(episodes, sources, genres, ROWS, BASE)
    study.write_once(
        OUT / "results.json",
        dict(
            answersSHA256=study.filehash(OUT / "answers.json"),
            gradesSHA256=study.filehash(OUT / "reviews.json"),
            cohorts=cohorts,
            costs=costs,
        ),
    )
    print(cohorts["all"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["freeze", "run-metered", "report"])
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    opts = cli.parse_args()
    if opts.action == "freeze":
        freeze()
    elif opts.action == "run-metered":
        run_metered(opts.workers)
    else:
        report()
