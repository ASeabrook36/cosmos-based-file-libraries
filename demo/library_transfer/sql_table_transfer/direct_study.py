"""Audit a source-verified, single-scalar completion using real planner and ordinary fallback receipts."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import report as resources
from demo.library_transfer.reader.engine import tokens

from . import direct_answer, native, native_grade, replay
from . import prepare as p

OUT = study.RECORDS / "sql-direct-result"


def freeze():
    files = [Path(__file__), Path(direct_answer.__file__), p.HERE / "direct_protocol.md", native.OUT / "design.json"]
    study.write_once(
        OUT / "design.json",
        dict(
            files={str(f.relative_to(study.ROOT)): study.filehash(f) for f in files},
            eligible=sorted(direct_answer.AGGREGATES),
            scope="caller requests one scalar on one named verified table; unknown intent may fail",
            cases=[q["id"] for q in native.select()],
            models=study.native.MODELS,
        ),
    )


def run():
    freeze()
    ordinary = study.read(native.OUT / "results.json")
    grades = {(r["id"], r["tier"], r["arm"]): r for r in ordinary["rows"]}
    receipts = {(r["id"], r["tier"], r["arm"]): r for r in study.read(native.OUT / "answers.json")}
    sel = study.read(p.OUT / "selection.json")
    source = {r["id"]: r for r in study.read(p.OUT / "results.json")["rows"]}
    history = resources.archived(native.OUT)
    rows = []
    for q in native.select():
        uid = q["id"]
        meta = sel["sources"][q["member"] + "#" + q["table"]]
        path = p.CACHE / "spider-sql-transfer" / q["member"]
        assert study.filehash(path) == meta["byteSHA"]
        table, _ = p.source(path, q["table"], meta["columns"])
        assert table.sha == meta["sha"]
        for tier in study.native.MODELS:
            observed = receipts[uid, tier, "typed"]
            prior = resources.usage(native.OUT, observed["planReceipt"], history)
            start = perf_counter()
            result = direct_answer.answer(table, observed["plan"], meta["byteSHA"])
            localMs = (perf_counter() - start) * 1000
            intent = native_grade.canonical(observed["plan"]) == native_grade.canonical(q["plan"])
            fed = observed["previewTokens"]
            record = Counter(prior)
            if result is None:
                base = grades[uid, tier, "ordinary900"]
                response = receipts[uid, tier, "ordinary900"]
                record.update(resources.usage(native.OUT, response["answerReceipt"], history))
                fed += response["sourceTokens"]
                localMs += source[uid]["variants"]["ordinary900"]["ms"]
                exact, supported = base["exact"], base["supported"]
                terminal = response["decision"]
                returned = tokens(p.compact(terminal))
                confident = terminal["status"] == "answer"
                status = "ordinary fallback"
            else:
                exact = replay.matches([result["value"]], source[uid]["publishedSQLValue"])
                supported = exact and intent and result["receipt"]["coverageComplete"]
                terminal = {k: v for k, v in result.items() if k != "receipt"}
                returned = tokens(p.compact(terminal))
                confident = True
                assert result["receiptSHA"] == observed["receiptSHA"] and "[C]" in result["text"]
                status = "direct complete scalar"
            original = grades[uid, tier, "typed"]
            rows.append(
                dict(
                    id=uid,
                    tier=tier,
                    db=q["db"],
                    route=status,
                    intent=bool(intent),
                    exact=bool(exact),
                    supported=bool(supported),
                    confidentWrong=bool(confident and not exact),
                    confidentUnsupported=bool(confident and not supported),
                    terminal=terminal,
                    modelEvidenceTokens=fed,
                    returnedClientTokens=returned,
                    providerInput=record["input_tokens"],
                    providerOutput=record["output_tokens"],
                    cached=record["cached_input_tokens"],
                    attempts=record["attempts"],
                    seconds=record["elapsedMs"] / 1000 + localMs / 1000,
                    localMs=localMs,
                    sourceSHA=meta["byteSHA"],
                    tierTwoTurnSupported=original["supported"],
                )
            )
    summarize = {}
    for tier in ("luna", "sol", "both"):
        subset = [r for r in rows if tier == "both" or r["tier"] == tier]
        grp = dict(
            n=len(subset),
            direct=sum(r["route"].startswith("direct") for r in subset),
            exact=sum(r["exact"] for r in subset),
            supported=sum(r["supported"] for r in subset),
            confidentWrong=sum(r["confidentWrong"] for r in subset),
            confidentUnsupported=sum(r["confidentUnsupported"] for r in subset),
            meanModelEvidence=mean(r["modelEvidenceTokens"] for r in subset),
            meanClientTokens=mean(r["returnedClientTokens"] for r in subset),
            meanProviderInput=mean(r["providerInput"] for r in subset),
            meanProviderOutput=mean(r["providerOutput"] for r in subset),
            medianSeconds=median(r["seconds"] for r in subset),
            meanSeconds=mean(r["seconds"] for r in subset),
        )
        for control in ("ordinary900", "ordinary5000", "typed"):
            pairs = [(r, grades[r["id"], r["tier"], control]) for r in subset]
            grp[control] = dict(
                wins=sum(a["supported"] and not b["supported"] for a, b in pairs),
                losses=sum(b["supported"] and not a["supported"] for a, b in pairs),
                meanProviderInputSaving=mean(b["providerInput"] - a["providerInput"] for a, b in pairs),
                meanSecondsSaving=mean(b["seconds"] - a["seconds"] for a, b in pairs),
            )
        summarize[tier] = grp
    data = dict(
        rows=rows,
        groups=summarize,
        source=study.filehash(native.OUT / "results.json"),
        design=study.filehash(OUT / "design.json"),
    )
    # Preserve the actual first measurement; reruns verify every deterministic field.
    dest = OUT / "results.json"
    if dest.exists():
        prior = study.read(dest)
        for a, b in zip(data["rows"], prior["rows"], strict=True):
            assert {k: v for k, v in a.items() if k not in ("seconds", "localMs")} == {
                k: v for k, v in b.items() if k not in ("seconds", "localMs")
            }
    else:
        study.write_once(dest, data)
    print(summarize)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run", action="store_true")
    if cli.parse_args().run:
        run()
    else:
        freeze()
