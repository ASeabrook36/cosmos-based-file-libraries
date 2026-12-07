"""Audit the exact transformation from physical worksheet coordinates to the publisher's tabular views."""

import json
from collections import Counter
from pathlib import Path

from openpyxl.utils import get_column_letter

from demo.library_transfer.eval import study
from demo.library_transfer.worksurface import reserve

from . import table_source as base
from .table_source_fetch import EVAL, OUT, PANELS


def impact(plan, row):
    """Return each physical row's actual contribution, including null filtering and aggregation semantics."""
    fields = plan["fields"]
    where = plan["where"]
    if where:
        x = row[fields[-1]]
        if where == "eq" and (x is None or str(x) != plan["literal"]):
            return ("skip",)
        if where == "nonnull" and x is None:
            return ("skip",)
        if where == "nonempty" and (x is None or not str(x).strip()):
            return ("skip",)
    op = plan["op"]
    if op == "count":
        return ("row",)
    v = row[fields[0]]
    if op == "distinct_trim":
        return ("skip",) if v is None or not str(v).strip() else ("distinct", str(v).strip())
    if op == "rating":
        return ("rating", 1 if str(v).startswith("Excellent") else 2 if str(v).startswith("Good") else 3)
    if op in ("avg_float", "sum_integer"):
        if v is None:
            return ("skip",)
        return (op, float(v))
    return ("sort", v, row[fields[1]])


def analyze():
    data = study.read(OUT / "results.json")
    allq = data["questions"]
    resolved = {}
    conversions = Counter()
    formulas = 0
    for persona in PANELS:
        files = base.source_index(persona)
        primary = EVAL / "resources/profiles" / persona / "tables"
        reg = study.read(primary / "registry.json")
        programs = [c for q in allq if q["persona"] == persona for c in q["tables"]]
        for tab in sorted({c["table"] for c in programs}):
            g = reg[tab]
            sa, raw, normalized, view, nr, formats = base.table_audit(persona, tab, g, files)
            original = reserve.CACHE / "input" / persona / sa["source"]
            assert study.filehash(original) == sa["revision"]
            local = Counter()
            unexplained = []
            literal_dropped = []
            missing_formula_rows = []
            sheets = study.read(OUT / "sheets" / persona / (tab + ".json"))
            assert sheets == json.loads(json.dumps(sa, ensure_ascii=False, default=base.canonical))
            for col_index, col in enumerate(sa["headers"]):
                for i, v in enumerate(view):
                    old = raw[i][col]
                    new = v[col]
                    reason = base.cell_match(old, new)
                    if reason == "different" and old is None and new == "":
                        reason = "native blank stored as empty text"
                    if reason == "different" and old == "None" and new == "":
                        reason = "literal None erased as empty text"
                        literal_dropped.append(f"{get_column_letter(col_index + 1)}{i + 2}")
                    if reason == "different":
                        unexplained.append([i + 2, col])
                    local[reason] += 1
                missing_formula_rows += sa["columnChecks"][col]["unavailableFormulaCaches"]
            conversions.update(local)
            formulas += len(missing_formula_rows)
            assert (
                not unexplained and sa["matchingRowExtent"]
                if "matchingRowExtent" in sa
                else not unexplained and len(raw) == len(view)
            )
            comparisons = {}
            for c in programs:
                if c["table"] != tab or c["query"] in comparisons:
                    continue
                pp = c["plan"]
                if pp["op"] == "max_return":
                    k = pp["fields"][1]
                    rank = lambda rr: sorted(range(len(rr)), key=lambda n: rr[n][k], reverse=True)
                    same = rank(raw) == rank(view)
                    diffs = (
                        []
                        if same
                        else [i + 2 for i, (a, b) in enumerate(zip(rank(raw), rank(view), strict=True)) if a != b]
                    )
                else:
                    diffs = [
                        i + 2 for i, (a, b) in enumerate(zip(raw, view, strict=True)) if impact(pp, a) != impact(pp, b)
                    ]
                    same = not diffs
                traceable = c["matchingRowExtent"] and not unexplained and c["publisherAgreement"]
                faithful = traceable and same and c["nativeTypedAgreement"]
                comparisons[c["query"]] = dict(
                    allOperandCoordinatesIdentified=traceable,
                    faithfulNativeOperator=faithful,
                    anyNativeFormulaWithoutCacheInReadColumns=any(
                        sa["columnChecks"][k]["unavailableFormulaCaches"] for k in pp["fields"]
                    ),
                    executorResultFromTypedSource=c["verifiedNativeTyped"],
                    publisherResult=c["verifiedView"],
                    numberOfRowsWithDifferentContributionOrOrder=len(diffs),
                    firstDifferingOriginalRows=diffs[:12],
                )
            resolved[persona, tab] = dict(
                original=sa["source"],
                revision=sa["revision"],
                sheet=sa["sheet"],
                sourceRows=len(raw),
                physicalBlankRows=sa["nativeFullyEmptyRows"],
                normalizedCells=local,
                droppedLiteralNone=literal_dropped,
                formulaWithoutExistingValue=missing_formula_rows,
                generatedFieldNames=sum(h["role"] == "generated blank-header name" for h in sa["headers"].values()),
                normalizedHeaderAndDataGeometry=sa["matchingRowExtent"]
                if "matchingRowExtent" in sa
                else len(raw) == len(view),
                comparisons=comparisons,
            )
    questions = []
    for q in allq:
        comp = [resolved[q["persona"], c["table"]]["comparisons"][c["query"]] for c in q["tables"]]
        plain = [c for c in q["tables"] if c["plan"]["op"] == "count" and not c["plan"]["where"]]
        questions.append(
            dict(
                id=q["id"],
                panel=q["persona"],
                kind=q["kind"],
                programs=len(comp),
                allLocated=all(c["allOperandCoordinatesIdentified"] for c in comp),
                allFaithful=all(c["faithfulNativeOperator"] for c in comp),
                unfilteredBodyCount=bool(plain),
                anyBlankPhysicalRowInBodyCount=any(c["sourcePhysicalEmptyRows"] for c in plain),
                sourceCorrections=q["id"] in data["analytic"],
            )
        )
    groups = {}
    for name, rs in (
        [("both", questions)]
        + [(p, [r for r in questions if r["panel"] == p]) for p in PANELS]
        + [(k, [r for r in questions if r["kind"] == k]) for k in ("cross_surface", "table_only")]
    ):
        groups[name] = dict(
            questions=len(rs),
            allPhysicalOperandSourcesLocated=sum(r["allLocated"] for r in rs),
            allNativeOperationsFaithful=sum(r["allFaithful"] for r in rs),
            bodyCount=sum(r["unfilteredBodyCount"] for r in rs),
            bodyCountsWithBlankRows=sum(r["anyBlankPhysicalRowInBodyCount"] for r in rs),
        )
    unique = [v for t in resolved.values() for v in t["comparisons"].values()]
    keys = {(p, t, q): v for (p, t), r in resolved.items() for q, v in r["comparisons"].items()}
    programs = [keys[q["persona"], c["table"], c["query"]] for q in allq for c in q["tables"]]
    results = dict(
        original=study.filehash(OUT / "results.json"),
        source=study.filehash(Path(__file__)),
        tables=len(resolved),
        allCells=conversions,
        totalCoordinateComparisons=sum(conversions.values()),
        formulaCellsWithoutCachedValue=formulas,
        uniquePrograms=len(unique),
        faithfulUnique=sum(p["faithfulNativeOperator"] for p in unique),
        allPrograms=len(programs),
        faithfulPrograms=sum(p["faithfulNativeOperator"] for p in programs),
        groups=groups,
        sheets={p + "#" + t: v for (p, t), v in resolved.items()},
        questionFlags=questions,
    )
    study.write_once(OUT / "coordinate-verification.json", results)
    print(
        {
            k: results[k]
            for k in [
                "tables",
                "allCells",
                "formulaCellsWithoutCachedValue",
                "faithfulUnique",
                "allPrograms",
                "faithfulPrograms",
                "groups",
            ]
        },
        flush=True,
    )


if __name__ == "__main__":
    analyze()
