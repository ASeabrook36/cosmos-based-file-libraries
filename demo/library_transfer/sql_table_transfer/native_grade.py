"""Reopen every accepted native response, verify source/intent, and include full charged planning cost."""

import hashlib
import json
import re
from collections import Counter
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import answers, planning, service
from demo.library_transfer.native_table_ops import report as resources
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops import operation

from . import native, replay
from . import prepare as p


def canonical(plan):
    if plan is None:
        return None

    def scalar(v):
        n = operation.number(v)
        return (str(n[0].normalize()), n[1]) if n else operation.norm(v)

    fs = sorted((f["column"], f["operator"], scalar(f["value"])) for f in plan.get("filters", []))
    rest = tuple(sorted((k, v) for k, v in plan.items() if k not in ("filters", "rightFilters")))
    right = tuple(sorted((f["column"], f["operator"], scalar(f["value"])) for f in plan.get("rightFilters", [])))
    return rest, tuple(fs), right


def cited(decision, text, explicit=None):
    for citation in decision["citations"]:
        item = citation.strip()
        for c in re.findall(r"\[[^\]\n]+\]", item) or ["[" + item + "]"]:
            if c in text and ((explicit is not None and c == explicit) or (explicit is None and ":L" in c)):
                return True
    return False


def summarize(rows):
    out = {}
    for tier in ("luna", "sol", "pooled"):
        for arm in ("typed", "ordinary900", "ordinary5000"):
            vs = [v for v in rows if (v["tier"] == tier or tier == "pooled") and v["arm"] == arm]
            out[tier + "/" + arm] = dict(
                n=len(vs),
                exact=sum(v["exact"] for v in vs),
                supported=sum(v["supported"] for v in vs),
                used=sum(v["used"] for v in vs),
                intent=sum(v["intent"] is True for v in vs),
                source=mean(v["source"] for v in vs),
                medianSeconds=median(v["seconds"] for v in vs),
                meanSeconds=mean(v["seconds"] for v in vs),
                providerInput=mean(v["providerInput"] for v in vs),
                cached=mean(v["cached"] for v in vs),
                providerOutput=mean(v["providerOutput"] for v in vs),
            )
    return out


def verify():
    native.freeze()
    root = native.OUT
    activation = study.read(root / "activation.json")
    assert activation["design"] == study.filehash(root / "design.json")
    assert activation["source"] == study.filehash(p.OUT / "results.json")
    src = study.read(p.OUT / "selection.json")
    d = {r["id"]: r for r in study.read(p.OUT / "results.json")["rows"]}
    qs = {q["id"]: q for q in native.select()}
    rows = study.read(root / "answers.json")
    assert len(rows) == 144
    index = {(r["id"], r["tier"], r["arm"]): r for r in rows}
    assert len(index) == 144
    graded = []
    physical = set()
    arch = resources.archived(root)
    costs = Counter()
    with study.context(root, root.name):
        for uid, q in qs.items():
            info = src["sources"][q["member"] + "#" + q["table"]]
            doc = p.title(q["db"], q["table"])
            path = p.CACHE / "spider-sql-transfer" / q["member"]
            assert study.filehash(path) == info["byteSHA"]
            tab, ids = p.source(path, q["table"], info["columns"])
            assert info["sha"] == tab.sha and p.digest(p.compact(ids)) == info["rowidSHA"]
            prev = native.preview(tab, doc)
            controls = {k: native.opening(tab, doc, d[uid]["variants"][k]) for k in ("ordinary900", "ordinary5000")}
            for tier, model in study.native.MODELS.items():
                choice = index[uid, tier, "typed"]
                label = choice["planReceipt"]
                physical.add(label)
                body = f"{planning.RULES}\n\nQuestion\n{q['question']}\n\nActive source preview\n{prev}"
                sp = study.native.session(label, body, planning.SCHEMA, model, False)
                expr = planning.args(sp["decision"])
                assert expr == choice["plan"]
                result = operation.execute(tab, expr)
                used = bool(result["certificate"])
                if used:
                    assert result["receiptSHA256"] == choice["receiptSHA"] and result["answer"] == choice["calcAnswer"]
                intent = canonical(expr) == canonical(q["plan"])
                compact = service.short(tab, expr, result, 160) if used else controls["ordinary900"]
                for arm in ("ordinary900", "ordinary5000", "typed"):
                    rr = index[uid, tier, arm]
                    ev = compact if arm == "typed" else controls[arm]
                    body = answers.prompt(
                        dict(title=doc, question=q["question"]),
                        {"text": ev},
                        {"expression": expr} if arm == "typed" and used else None,
                    )
                    label = rr["answerReceipt"]
                    physical.add(label)
                    actual = study.native.session(label, body, answers.ANSWER, model, False)["decision"]
                    assert (
                        actual == rr["decision"]
                        and p.digest(ev) == rr["sourceTextSHA"]
                        and rr["sourceTokens"] == tokens(ev)
                    )
                    assert rr["previewTokens"] == (tokens(prev) if arm == "typed" else 0)
                    iscalc = arm == "typed" and used
                    exact = actual["status"] == "answer" and replay.matches(
                        actual["values"], d[uid]["publishedSQLValue"]
                    )
                    if iscalc:
                        scope = intent and replay.matches(result["answer"], d[uid]["publishedSQLValue"])
                        valid_cite = cited(actual, ev, "[C]")
                    else:
                        ctrl = "ordinary900" if arm == "typed" else arm
                        v = d[uid]["variants"][ctrl]
                        scope = v["supported"]
                        valid_cite = cited(actual, ev) or (
                            not q["plan"]["filters"]
                            and q["plan"]["op"] == "countRows"
                            and cited(actual, ev, "[" + doc + "]")
                        )
                    cost = resources.usage(root, label, arch)
                    if arm == "typed":
                        cost.update(resources.usage(root, choice["planReceipt"], arch))
                    graded.append(
                        dict(
                            id=uid,
                            tier=tier,
                            arm=arm,
                            source=rr["previewTokens"] + rr["sourceTokens"],
                            used=iscalc,
                            intent=intent if arm == "typed" else None,
                            referenceMatches=scope,
                            validCitation=valid_cite,
                            exact=exact,
                            supported=bool(exact and scope and valid_cite),
                            providerInput=cost["input_tokens"],
                            providerOutput=cost["output_tokens"],
                            cached=cost["cached_input_tokens"],
                            seconds=cost["elapsedMs"] / 1000,
                            attempts=cost["attempts"],
                        )
                    )
        meter_files = sorted((study.native.WORK / "meter").glob("*.json"))
        meter_archive = root / "quota-guard.json"
        if meter_files:
            readings = [(obs.name, obs.read_text()) for obs in meter_files]
        else:
            readings = [(v["source"], v["original"]) for v in study.read(meter_archive)["sourceObservations"]]
        meters = []
        for filename, raw in readings:
            value = json.loads(raw)
            levels = [v["usedPercent"] for v in [value["primary"], value["secondary"]] if v]
            assert value["limitId"] == "codex" and not value["spendControlReached"] and levels and max(levels) < 90
            meters.append(
                dict(source=filename, original=raw, hash=hashlib.sha256(raw.encode()).hexdigest(), percent=max(levels))
            )
        for label in sorted(physical):
            costs.update(resources.usage(root, label, arch))
        assert len(meters) >= costs["attempts"]
        study.write_once(
            root / "quota-guard.json",
            dict(
                cap=90,
                sourceObservations=meters,
                physicalSessions=len(physical),
                totalCharged=costs,
                protocolExcludedAttempts=sum(v["attempts"] for v in arch.values()),
            ),
        )
    groups = summarize(graded)
    study.write_once(
        root / "results.json",
        dict(
            groups=groups,
            rows=graded,
            answerHash=study.filehash(root / "answers.json"),
            guard=study.filehash(root / "quota-guard.json"),
        ),
    )
    print(groups)
    return groups, graded


def report():
    g, rows = verify()
    qs = native.select()
    dbs = Counter(q["db"] for q in qs)
    table = [
        "| Model | Source / allowance | Correct value | Fully supported | Mean source tokens | Mean provider input / output | Median seconds |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for tier in ("luna", "sol"):
        for arm, label in (
            ("ordinary900", "Passages 900"),
            ("ordinary5000", "Passages 5,000"),
            ("typed", "Calculation with model planning"),
        ):
            v = g[tier + "/" + arm]
            table.append(
                f"| {tier.title()} | {label} | {v['exact']}/{v['n']} | {v['supported']}/{v['n']} | {v['source']:.0f} | {v['providerInput']:.0f} / {v['providerOutput']:.0f} | {v['medianSeconds']:.1f} |"
            )
    text = [
        "# Model-chosen calculations on the larger original Spider tables",
        f"The study uses 24 original, separately authored questions on {len(set((q['db'], q['table']) for q in qs))} physical tables across {len(dbs)} databases, with more than 5,000 source tokens in every table. Each reader was given the source table name. Two proper native model tiers each answered all 24 questions under three conditions.",
        "\n".join(table),
        f"The Luna planner issued a complete-source operation {g['luna/typed']['used']}/24 times and its expression agreed with the publisher’s operation {g['luna/typed']['intent']}/24 times. Sol reached {g['sol/typed']['used']}/24 and {g['sol/typed']['intent']}/24. Matching an answer by coincidence earns only value agreement. The complete-support column requires the original executable answer, a citation present in the actual evidence and complete evidence for an equivalent calculation. Every provider event and original-source calculation was replayed.",
        "The ordinary agent received a complete source row count alongside hybrid passages and the best adjacent passage. The calculation agent saw the same known table, then chose its own expression from a schema and up to three examples. A complete result was passed to a second genuinely separate model call with a compact interpreted expression and source receipt. Declines fell back to the ordinary 900-token packet. The source and provider totals charge both model calls and retained repeat attempts. Source certification is stricter than merely getting the number. The paired ordinary cases may find the right value on incomplete rows.",
        "The preregistered grade recognizes permutation of equivalent conjuncts and normalization of literals. Other syntactically different expressions are conservatively classified as unverified. The supplied numerical result comes from original SQL, so it can disagree with the semantics intended by an English question, including padded codes in the airport data. The study covers known-table aggregate tasks; it cannot measure table discovery, broad query prevalence or prose retrieval. Only one selected question is from Spider’s separate published test split.",
        "[Per-case decisions and costs](sql-large-table-native/results.json) · [Original source test](sql-table-transfer.md) · [Protocol](../../demo/library_transfer/sql_table_transfer/native_protocol.md) · [Account and attempt ledger](sql-large-table-native/quota-guard.json)",
    ]
    path = study.RECORDS / "sql-large-table-native.md"
    body = "\n\n".join(text) + "\n"
    if path.exists():
        assert path.read_text() == body
    else:
        path.write_text(body)


if __name__ == "__main__":
    report()
