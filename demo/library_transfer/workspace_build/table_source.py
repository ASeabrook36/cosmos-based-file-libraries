"""Verify the published workplace table programs against in-place original Excel cells, without executing supplied code."""

import math
import re
import sys
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from statistics import mean

import openpyxl
import pyarrow.parquet as pq
from openpyxl.utils import get_column_letter

from demo.library_transfer.eval import study
from demo.library_transfer.worksurface import reserve

from .table_source_fetch import EVAL, OUT, PANELS, ROOT

ID = r'("[^"]+"|[a-zA-Z_]\w*)'
LIT = r"'((?:''|[^'])*)'"


def col(s):
    return s.strip('"') if s else None


def parse(query, table):
    statement = re.fullmatch(r"SELECT (.+?) FROM " + ID + r"(.*)", query, re.I)
    if not statement or col(statement[2]) != table:
        raise ValueError("Unsupported source operator or table")
    left, tail = statement[1], statement[3].strip()
    left = re.sub(r" AS [a-zA-Z_]\w*$", "", left, flags=re.I)
    op = ""
    used = []
    where = None
    value = None
    if left.upper() == "COUNT(*)":
        op = "count"
    elif m := re.fullmatch(r"COUNT\(DISTINCT NULLIF\(TRIM\(CAST\(" + ID + r" AS VARCHAR\)\), ''\)\)", left, re.I):
        op = "distinct_trim"
        used = [col(m[1])]
    elif m := re.fullmatch(r"(SUM|AVG)\(CAST\(" + ID + r" AS (INTEGER|FLOAT)\)\)", left, re.I):
        op = m[1].lower() + "_" + m[3].lower()
        used = [col(m[2])]
    elif m := re.fullmatch(
        r"AVG\(CASE WHEN " + ID + r" LIKE 'Excellent%' THEN 1 WHEN " + ID + r" LIKE 'Good%' THEN 2 ELSE 3 END\)",
        left,
        re.I,
    ):
        assert m[1] == m[2]
        op = "rating"
        used = [col(m[1])]
    elif m := re.fullmatch(ID, left):
        op = "max_return"
        used = [col(m[1])]
    else:
        raise ValueError("Unknown aggregate expression")
    if tail:
        if m := re.fullmatch(r"WHERE NULLIF\(TRIM\(CAST\(" + ID + r" AS VARCHAR\)\), ''\) IS NOT NULL", tail, re.I):
            where = "nonempty"
            used.append(col(m[1]))
        elif m := re.fullmatch(r"WHERE (?:CAST\(" + ID + r" AS VARCHAR\)|" + ID + r") = " + LIT, tail, re.I):
            where = "eq"
            used.append(col(m[1] or m[2]))
            value = m[3].replace("''", "'")
        elif m := re.fullmatch(r"WHERE " + ID + r" IS NOT NULL", tail, re.I):
            where = "nonnull"
            used.append(col(m[1]))
        elif m := re.fullmatch(r"ORDER BY " + ID + r" DESC LIMIT 1", tail, re.I):
            assert op == "max_return"
            used.append(col(m[1]))
        else:
            raise ValueError("Unknown source predicate or ordering")
    return dict(op=op, fields=used, where=where, literal=value)


def close_enough(a, b):
    if isinstance(a, (float, int)) and isinstance(b, (float, int)):
        return math.isclose(a, b, abs_tol=1e-8) or math.isclose(round(a, 2), b, abs_tol=1e-8)
    return a == b


def run_plan(plan, rows):
    cols = plan["fields"]
    where = plan["where"]
    op = plan["op"]
    if where:
        vals = [r[cols[-1]] for r in rows]
        if where == "eq":
            keep = [v is not None and str(v) == plan["literal"] for v in vals]
        elif where == "nonempty":
            keep = [v is not None and bool(str(v).strip()) for v in vals]
        else:
            keep = [v is not None for v in vals]
        selected = [r for r, ok in zip(rows, keep, strict=True) if ok]
    else:
        selected = rows
    if op == "count":
        return len(selected)
    vals = [r[cols[0]] for r in selected if r[cols[0]] is not None]
    if op == "distinct_trim":
        return len(set(str(x).strip() for x in vals if str(x).strip()))
    if op == "sum_integer":
        return sum(round(float(x)) for x in vals) if vals else None
    if op == "avg_float":
        return mean(float(x) for x in vals) if vals else None
    if op == "rating":
        return (
            mean(1 if str(x).startswith("Excellent") else 2 if str(x).startswith("Good") else 3 for x in vals)
            if vals
            else None
        )
    if op == "max_return":
        with_value = [r for r in selected if r[cols[1]] is not None]
        return max(with_value, key=lambda r: r[cols[1]])[cols[0]] if with_value else None
    raise ValueError(op)


def text(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat(sep=" ") if isinstance(v, datetime) else v.isoformat()
    if v is None:
        return None
    return str(v)


def cell_match(native, view):
    if native is None and view is None:
        return "blank"
    if type(native) is type(view) and native == view:
        return "exact"
    if native is None or view is None:
        return "different"
    if isinstance(native, (date, datetime)):
        s = str(view)
        try:
            v = datetime.fromisoformat(s)
            n = native if isinstance(native, datetime) else datetime.combine(native, datetime.min.time())
            if v == n:
                return "date serialization"
        except ValueError:
            pass
    if type(native) in (int, float):
        try:
            if Decimal(str(native)) == Decimal(str(view)):
                return "numeric serialization"
        except InvalidOperation:
            pass
    if type(native) is str and type(view) is str and native.strip() == view.strip():
        return "outer whitespace"
    if text(native) == view:
        return "text serialization"
    return "different"


def native_sheet(path, sheet):
    if path.suffix.casefold() == ".xls":
        sys.path.insert(0, str(EVAL / "native-reader")) if str(EVAL / "native-reader") not in sys.path else None
        import xlrd

        assert xlrd.__version__ == "2.0.1"
        book = xlrd.open_workbook(file_contents=path.read_bytes(), on_demand=True)
        sh = book.sheet_by_name(sheet)
        rows = []
        for j in range(sh.nrows):
            row = []
            for c in sh.row(j):
                if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    v = None
                elif c.ctype == xlrd.XL_CELL_DATE:
                    v = xlrd.xldate_as_datetime(c.value, book.datemode)
                else:
                    v = c.value
                row.append(v)
            rows.append(row)
        book.release_resources()
        return rows, {}, {}
    data = path.read_bytes()
    wb = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True)
    formula = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=False)
    try:
        sh = wb[sheet]
        raw = formula[sheet]
        rows = [[c.value for c in rr] for rr in sh.iter_rows()]
        expressions = {
            c.coordinate: c.value for rr in raw.iter_rows() for c in rr if getattr(c, "data_type", "") == "f"
        }
        ftypes = {
            c.coordinate: c.number_format for rr in sh.iter_rows() for c in rr if getattr(c, "value", None) is not None
        }
    finally:
        wb.close()
        formula.close()
    return rows, expressions, ftypes


def canonical(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


def table_audit(persona, table, reg, declared):
    p = EVAL / "resources/profiles" / persona / "tables" / reg["parquet"]
    parquet = pq.read_table(p)
    name = reg["source_file"]
    rel = f"task_{reg['task'].zfill(3)}/{name}"
    f = reserve.CACHE / "input" / persona / rel
    assert study.filehash(f) == declared[rel]
    nr, formula, formats = native_sheet(f, reg["sheet"])
    hdr = [c["name"] for c in reg["columns"]]
    assert parquet.column_names == [*hdr, "_source_file", "_source_sheet", "_source_row_id"]
    view = parquet.to_pylist()
    assert len(view) == reg["rows"]
    assert all(
        r["_source_file"] == name and r["_source_sheet"] == reg["sheet"] and r["_source_row_id"] == i
        for i, r in enumerate(view)
    )

    def rv(i, j):
        return nr[i][j] if i < len(nr) and j < len(nr[i]) else None

    last_value = max((i + 1 for i, row in enumerate(nr) if any(x is not None for x in row)), default=0)
    last_formula = max((openpyxl.utils.cell.coordinate_to_tuple(k)[0] for k in formula), default=0)
    native_end = max(last_value, last_formula)
    raw = [dict(zip(hdr, (rv(i, j) for j in range(len(hdr))), strict=True)) for i in range(1, native_end)]
    modes = {}
    examples = {}
    header = {}
    stringlike = {c.name: str(c.type) in {"string", "large_string"} for c in parquet.schema}
    # A separate lookup preserves lexical sort on a source number when the official view changed it to text.
    normalized = []
    for colidx, key in enumerate(hdr):
        h = rv(0, colidx)
        orig = reg["columns"][colidx]["orig"]
        role = "generated blank-header name" if h is None and re.fullmatch(r"Unnamed:\s*\d+", orig) else "native header"
        if h is not None and str(h).strip() != str(orig).strip():
            role = "transformed header"
        header[key] = dict(cell=f"{get_column_letter(colidx + 1)}1", native=canonical(h), published=orig, role=role)
        stats = Counter()
        bad = []
        uncached = []
        for i, row in enumerate(view):
            v = rv(i + 1, colidx)
            a = f"{get_column_letter(colidx + 1)}{i + 2}"
            m = cell_match(v, row[key])
            stats[m] += 1
            if m == "different" and len(bad) < 4:
                bad.append(dict(coord=a, native=canonical(v), view=row[key]))
            if a in formula and v is None:
                uncached.append(a)
        examples[key] = bad
        modes[key] = dict(comparisons=stats, unavailableFormulaCaches=uncached)
    for row in raw:
        normalized.append({k: text(v) if stringlike[k] else v for k, v in row.items()})
    audit = dict(
        panel=persona,
        table=table,
        source=rel,
        revision=declared[rel],
        sheet=reg["sheet"],
        viewSHA=study.filehash(p),
        publishedRows=len(view),
        nativeEnd=native_end,
        nativeNonemptyEnd=last_value,
        nativeSuppliedBody=len(raw),
        nativeFullyEmptyRows=[i + 2 for i, r in enumerate(raw) if all(v is None for v in r.values())],
        fileColumnIdentity=True,
        sourceRowIdConvention="0-based publisher body ID; candidate native Excel row = id + 2",
        nativeColumns=len(hdr),
        headers=header,
        columnChecks=modes,
        firstMismatches={k: v for k, v in examples.items() if v},
        ranges={h: f"{get_column_letter(i + 1)}2:{get_column_letter(i + 1)}{len(view) + 1}" for i, h in enumerate(hdr)},
        numericSourceColumns=[k for k in hdr if any(isinstance(r[k], (float, int)) for r in raw)],
    )
    return audit, raw, normalized, view, nr, formats


def source_index(persona):
    m = study.read(ROOT / persona / "intake/complete.json")
    return {v["path"]: v["revision"] for v in m["files"]}


def run():
    # Verify the original 127-file ingestion lock without accessing any retrieval hit or answer.
    from .freeze import verify

    frozen = verify()
    regs = {}
    rows = []
    ss = {}
    analytic = {}
    for persona in PANELS:
        regpath = EVAL / "resources/profiles" / persona / "tables/registry.json"
        reg = study.read(regpath)
        qs = study.read(EVAL / persona / "gold.json")
        all_tables = {e["table"] for q in qs for e in q["gold_evidence"] if e["surface"] == "table"}
        tables = {t: table_audit(persona, t, reg[t], source_index(persona)) for t in sorted(all_tables)}
        for t, (audit, *_) in tables.items():
            study.write_once(OUT / "sheets" / persona / (t + ".json"), audit)
        for q in qs:
            es = [e for e in q["gold_evidence"] if e["surface"] == "table"]
            if not es:
                continue
            checks = []
            for e in es:
                tab = e["table"]
                a, raw, normalized, v, nr, formats = tables[tab]
                plan = parse(e["query"], tab)
                pub = run_plan(plan, v)
                pub_agrees = close_enough(pub, e["verified_result"])
                try:
                    nat = run_plan(plan, raw)
                    native_error = None
                except (TypeError, ValueError) as err:
                    nat = None
                    native_error = str(err)
                norm = run_plan(plan, normalized)
                flds = set(plan["fields"])
                cols = flds or set(a["headers"])
                wrong = {c: a["columnChecks"][c]["comparisons"].get("different", 0) for c in cols}
                uncache = sum(len(a["columnChecks"][c]["unavailableFormulaCaches"]) for c in cols)
                same_len = len(raw) == len(v)
                trace = pub_agrees and same_len and not any(wrong.values()) and not uncache and close_enough(norm, pub)
                checks.append(
                    dict(
                        table=tab,
                        source=a["source"],
                        sourceSHA=a["revision"],
                        sheet=a["sheet"],
                        query=e["query"],
                        plan=plan,
                        publisherResult=e["verified_result"],
                        verifiedView=pub,
                        verifiedNativeTyped=canonical(nat),
                        nativeError=native_error,
                        nativeProjected=norm,
                        publisherAgreement=pub_agrees,
                        nativeTypedAgreement=close_enough(nat, pub) and not native_error,
                        physicalValueTrace=trace,
                        matchingRowExtent=same_len,
                        missingCachedOperands=uncache,
                        comparedCellDifferences=sum(wrong.values()),
                        namedFields={c: a["headers"][c] for c in flds},
                        sourceRanges={c: a["ranges"][c] for c in flds},
                        rowCountSourceRange=f"2:{len(v) + 1}",
                        sourcePhysicalEmptyRows=a["nativeFullyEmptyRows"],
                        sheetAudit=f"sheets/{persona}/{tab}.json",
                    )
                )
                if q["id"] in ANALYTIC:
                    analytic[q["id"]] = human_check(q, e, a, nr, formats)
            rows.append(
                dict(
                    id=q["id"],
                    persona=persona,
                    kind=q["task_type"],
                    question=q["question"],
                    key=q["gold_answer"],
                    tables=checks,
                )
            )
        regs[persona] = dict(
            allQuestions=len(qs),
            questionsSHA=study.filehash(EVAL / persona / "gold.json"),
            registrySHA=study.filehash(regpath),
        )
    unique = {(c["table"], c["query"]): c for r in rows for c in r["tables"]}
    for key, rs in (
        [("both", rows)]
        + [(p, [r for r in rows if r["persona"] == p]) for p in PANELS]
        + [(k, [r for r in rows if r["kind"] == k]) for k in ("table_only", "cross_surface")]
    ):
        ss[key] = dict(
            questions=len(rs),
            evidencePrograms=sum(len(r["tables"]) for r in rs),
            allPublishedOperandsReplayed=sum(all(c["publisherAgreement"] for c in r["tables"]) for r in rs),
            allNativeProjectedSourceTrace=sum(all(c["physicalValueTrace"] for c in r["tables"]) for r in rs),
            allNativeTypedAgreement=sum(all(c["nativeTypedAgreement"] for c in r["tables"]) for r in rs),
        )
    study.write_once(
        OUT / "results.json",
        dict(
            protocol=study.filehash(Path(__file__).with_name("table_source_protocol.md")),
            code=study.filehash(Path(__file__)),
            originalFreeze=frozen["panels"],
            inputs=regs,
            publisherFiles=study.filehash(OUT / "publisher-views.json"),
            questionCoverage=ss,
            uniquePrograms=len(unique),
            uniqueNativeTraces=sum(c["physicalValueTrace"] for c in unique.values()),
            analytic=analytic,
            questions=rows,
        ),
    )
    print(ss, len(unique), len(analytic), flush=True)


ANALYTIC = {
    "ws_lite_386_aq001",
    "ws_lite_386_aq002",
    "ws_lite_388_aq001",
    "ws_lite_388_aq002",
    "ws_lite_44_aq002",
    "ws_lite_44_aq003",
    "ws_lite_45_aq002",
}


def human_check(q, e, a, rows, formats):
    from openpyxl.utils.cell import coordinate_to_tuple

    uid = q["id"]

    def at(address):
        i, j = coordinate_to_tuple(address)
        return rows[i - 1][j - 1]

    key = q["gold_answer"]
    if uid == "ws_lite_386_aq001":
        cells = ["B4", "B5", "C4", "C5", "D4", "D5"]
        assert at("B5") == "LaunchApp" and at("C4") == "MAU" and at("D4") == "Conversion Rate"
        independent = at("C5")
        status = "conflicts"
        why = "The launch row reports the monthly active user count in C5. The program sums the conversion rate from D5, stored as 1 and displayed as 100.0%."
    elif uid == "ws_lite_386_aq002":
        cells = ["E4", "F4", "F5", *[f"E{i}" for i in range(5, 15)]]
        assert at("E4") == "Sentiment Polarity" and at("F4") == "Sentiment Score"
        independent = sum(at(f"E{i}") == "Negative" for i in range(5, 15))
        status = "conflicts"
        why = "The key searches the numeric score column for the literal Negative. The sentiment polarity column marks nine negative among ten annotated responses in the declared sheet. The sheet is a sample, so this count cannot establish incidence among unannotated respondents."
    elif uid == "ws_lite_388_aq001":
        cells = ["A3", "J3", *[f"J{i}" for i in range(4, 13)]]
        coded = [1 if str(at(f"J{i}")).startswith("Excellent") else 2 for i in range(4, 13)]
        independent = dict(excellent=coded.count(1), good=coded.count(2), meanIfProgramScaleAssumed=mean(coded))
        status = "conflicts"
        why = "The original records are nine named team members with categorical grades. The program includes header/summary text as ratings and assigns a numeric scale. The sheet does not make that scale a team-level measure."
    elif uid == "ws_lite_388_aq002":
        cells = ["A2", "C2", "D2", "E2", "A4", "C4", "D4", "E4"]
        independent = dict(
            meanJanFebActual=mean([at("C4"), at("D4")]), meanIncludingMarchEstimate=mean([at("C4"), at("D4"), at("E4")])
        )
        status = "conflicts"
        why = "The program selects January alone. The authored row supplies January and February actuals and a separately marked March estimate. The formula cannot represent the plural months requested under either convention."
    elif uid == "ws_lite_45_aq002":
        cells = ["A2", "B2", "C2", "D2", "A5", "B5", "C5", "D5"]
        independent = mean(at(address) for address in ["B5", "C5", "D5"])
        status = "conflicts"
        why = "Distribution Cost is a row across three product columns, B5:D5. The query averages only the second product column; the true unweighted three-product mean is 0.06333."
    elif uid in ("ws_lite_44_aq002", "ws_lite_44_aq003"):
        letter = "I" if uid.endswith("2") else "E"
        colidx = ord(letter) - 65
        vals = [(r[colidx], r[1], i + 1) for i, r in enumerate(rows) if i and type(r[colidx]) in (float, int)]
        maximum = max(v[0] for v in vals)
        winners = [(f, idx) for n, f, idx in vals if n == maximum]
        cells = ["B1", letter + "1", *[address for _, i in winners for address in [f"B{i}", f"{letter}{i}"]]]
        independent = dict(maximum=maximum, featureNames=[v for v, _ in winners])
        status = "conflicts"
        why = (
            "The original comparison column is numeric. The benchmark sorts text. Its returned feature does not reach the numeric maximum."
            + (" The original has a three-way tie." if len(winners) > 1 else "")
        )
    else:
        raise ValueError(uid)
    return dict(
        id=uid,
        source=a["source"],
        sha256=a["revision"],
        sheet=a["sheet"],
        question=q["question"],
        publishedAnswer=key,
        sourceAnswer=independent,
        questionAgreement=status,
        reason=why,
        cells=[dict(address=k, value=canonical(at(k)), format=formats.get(k)) for k in cells],
    )


if __name__ == "__main__":
    run()
