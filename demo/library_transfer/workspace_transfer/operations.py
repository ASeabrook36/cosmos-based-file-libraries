"""Build a local directory of source-backed worksheets, rectangular tables and explicit text fields."""

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from demo.library_transfer.mixed_operations.reader import wire
from demo.library_transfer.verified_table_ops.operation import Table, execute
from demo.library_transfer.verified_table_ops.plan import Planner

TOTAL = re.compile(r"^(?:sub[ -]?total|grand total|total|overall total|合计|总计)\s*[:：]?$", re.I)
DEPENDENCY = re.compile(
    r"\b(?:depend\w*|dependencies|derived|upstream|downstream|lineage|prerequisite\w*|"
    r"required (?:input|source|file)s?|files? required|handoff|across|combined with|also appears|cross-reference)\b",
    re.I,
)
ROW_COUNT = re.compile(
    r"\b(?:how many|number of|count of|count the|total)\s+"
    r"(?:(?:data|populated|nonempty|total|body)\s+)*(?:rows|records|entries)\b",
    re.I,
)
FILE_RESULT = re.compile(r"\b(?:which|what)\s+(?:[\w-]+\s+){0,2}(?:file|workbook|document|source)\b", re.I)
ENUMERATE = (
    r"\b(?:how many|list(?: all)?(?: the)?|name(?: all)?(?: the)?"
    r"|what are (?:all )?(?:the )?(?:names of (?:the )?)?|which)"
)
LIST_SHEETS = re.compile(ENUMERATE + r"\s*(?:worksheets|sheets)\b", re.I)
LIST_FIELDS = re.compile(ENUMERATE + r"\s*(?:columns|headers|fields)\b", re.I)
FILTER_WORD = re.compile(
    r"\b(?:where|whose|with|except|excluding|between|greater|less|more|below|above|before|after|matching|having)\b",
    re.I,
)


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", str(s)).casefold().split())


def named(q, label):
    name = norm(label)
    return bool(name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", q))


def digest(value):
    return hashlib.sha256(wire(value).encode()).hexdigest()


def text_at(doc, a):
    value = doc["text"][a["start"] : a["end"]]
    if a["location"]["type"] == "json" and value.startswith('"'):
        return str(json.loads(value))
    return value


def quote_pattern(value):
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(s) for s in value.split()) + r"(?!\w)", re.I)


def table_key(a):
    loc = a["location"]
    return loc.get("type"), loc.get("sheet"), loc.get("part"), loc.get("table")


@dataclass
class Grid:
    document: int
    sheet: str | None
    header_row: int
    columns: tuple
    headers: tuple
    members: dict
    numbers: tuple
    operands: dict
    table: Table
    ambiguous_formula: bool
    projected_formats: tuple
    planner: Planner | None = None

    def get_plan(self, q, plain_count):
        if plain_count:
            return {"op": "countRows"}
        if self.planner is None:
            self.planner = Planner(self.table)
        return self.planner.plan(q)


def build_grid(d, doc, sheet, grid):
    header_rows = {a["location"]["row"] for a in grid if a["kind"] == "table_header"}
    if len(header_rows) != 1:
        return None
    h = next(iter(header_rows))
    headers = sorted((a for a in grid if a["location"]["row"] == h), key=lambda a: a["location"]["column"])
    cols = tuple(a["location"]["column"] for a in headers)
    names = tuple(text_at(doc, a) for a in headers)
    if len(cols) < 2 or len(set(cols)) != len(cols) or len(set(map(norm, names))) != len(names):
        return None
    members = defaultdict(dict)
    for a in grid:
        loc = a["location"]
        if loc["row"] <= h:
            continue
        bucket = members[loc["row"]]
        if loc["column"] not in cols or loc["column"] in bucket:
            return None
        bucket[loc["column"]] = a
    rows = tuple(sorted(members))
    if not rows or rows != tuple(range(h + 1, rows[-1] + 1)):
        return None
    values = []
    operand_spans = {}
    fmts = [set() for _ in cols]
    uncached = False
    for i, r in enumerate(rows):
        group = members[r]
        if len(group) < 2:
            return None
        cells = []
        for j, c in enumerate(cols):
            a = group.get(c)
            v = text_at(doc, a) if a else ""
            cells.append(v)
            if a:
                loc = a["location"]
                operand_spans[i, j] = (a["start"], a["end"])
                uncached |= loc.get("dataType") == "f" and not loc.get("cached", False)
                if v and "numberFormat" in loc:
                    fmts[j].add(loc["numberFormat"])
        if any(TOTAL.fullmatch(x.strip()) for x in cells[:2]) or tuple(map(norm, cells)) == tuple(map(norm, names)):
            return None
        values.append(cells)
    source_table = Table(doc["revision"], list(names), values, "", {})
    return Grid(
        d,
        sheet,
        h,
        cols,
        names,
        members,
        rows,
        operand_spans,
        source_table,
        uncached,
        tuple(tuple(sorted(v)) for v in fmts),
    )


class Catalog:
    def __init__(self, docs):
        self.docs = docs
        self.grids = []
        self.sheets = defaultdict(list)
        self.fields = defaultdict(list)
        self.paths = defaultdict(list)
        for d, doc in enumerate(docs):
            self.paths[norm(Path(doc["title"]).name)].append(d)
            grid = defaultdict(list)
            keys = {}
            for a in doc["atoms"]:
                loc = a["location"]
                if a["kind"] == "sheet":
                    self.sheets[d].append((loc["sheet"], a))
                if a["kind"] in ("cell", "table_header") and "row" in loc:
                    grid[table_key(a)].append(a)
                elif a["kind"] == "key":
                    keys[a["id"]] = a
                elif a["kind"] == "value" and a["context"] and a["context"][-1] in keys:
                    k = keys[a["context"][-1]]
                    self.fields[norm(text_at(doc, k))].append((d, k, a))
            for (_, sheet, _, _), items in grid.items():
                g = build_grid(d, doc, sheet, items)
                if g:
                    self.grids.append(g)

        self.grid_counts = defaultdict(int)
        self.first_word = defaultdict(set)
        self.document_paths = {norm(d["title"]): i for i, d in enumerate(docs)}
        labels = set(self.paths) | set(self.document_paths) | set(self.fields)
        labels.update(norm(label) for group in self.sheets.values() for label, a in group)
        self.quote_terms = defaultdict(set)
        for i, doc in enumerate(docs):
            if doc["status"] != "opaque":
                for word in set(re.findall(r"\w{3,}", doc["text"].casefold())):
                    self.quote_terms[word].add(i)
        for g in self.grids:
            self.grid_counts[g.document] += 1
            labels.update(norm(c) for c in g.headers)
            if g.sheet:
                labels.add(norm(g.sheet))
        for label in labels:
            word = re.search(r"\w+", label)
            if word:
                self.first_word[word[0]].add(label)

    def mentions(self, q):
        candidates = set()
        for word in set(re.findall(r"\w+", q)):
            candidates.update(self.first_word.get(word, ()))
        return {label for label in candidates if named(q, label)}

    def named_files(self, mentions):
        qualified = [self.document_paths[p] for p in mentions if p in self.document_paths]
        if qualified:
            return sorted(set(qualified))
        return [i for name in mentions for i in self.paths.get(name, ())]

    def propose(self, question, discovered):
        q = norm(question)
        if DEPENDENCY.search(q) or re.search(r"\b(?:and why|explain|compare|summarize|describe)\b", q):
            return None
        mentions = self.mentions(q)
        named_docs = self.named_files(mentions)
        if named_docs and (len(named_docs) != 1 or named_docs[0] not in discovered):
            return None
        if (
            LIST_SHEETS.search(q)
            and not ROW_COUNT.search(q)
            and len(named_docs) == 1
            and not re.search(r"\b(?:contain|have|where|include|with)\b", q)
        ):
            d = named_docs[0]
            entries = self.sheets.get(d, [])
            if entries:
                names = [x[0] for x in entries]
                return self.simple(
                    d,
                    "countSheets" if "how many" in q else "listSheets",
                    len(names) if "how many" in q else names,
                    [a for _, a in entries],
                )
        literal = self.locate(question, discovered)
        if literal:
            return literal
        sheet_scope = {
            (d, norm(label))
            for d, entries in self.sheets.items()
            if not named_docs or d in named_docs
            for label, _ in entries
            if norm(label) in mentions
        }
        possible = []
        for g in self.grids:
            if named_docs and g.document not in named_docs:
                continue
            if sheet_scope and (g.document, norm(g.sheet)) not in sheet_scope:
                continue
            if (
                re.search(r"\b(?:sheet|worksheet)\b", q)
                and not sheet_scope
                and len(self.sheets.get(g.document, ())) > 1
            ):
                continue
            fields = [c for c in g.headers if len(norm(c)) >= 4 and norm(c) in mentions]
            has_sheet = bool(g.sheet and norm(g.sheet) in mentions)
            if has_sheet or fields or (named_docs and self.grid_counts[g.document] == 1):
                possible.append((int(has_sheet), len(fields), g))
        if possible:
            best = max((sheet, count) for sheet, count, g in possible)
            finalists = [g for sheet, count, g in possible if (sheet, count) == best]
            if len(finalists) == 1 and finalists[0].document in discovered:
                result = self.operate(question, finalists[0], bool(named_docs), best[0])
                if result:
                    return result
        if re.search(r"\b(?:what|which|who|when|give)\b", q) and not re.search(
            r"\b(?:how many|list|average|total|all| and )\b", q
        ):
            matches = []
            for key in mentions:
                items = self.fields.get(key, ())
                if len(key) < 4:
                    continue
                matches.extend((d, k, a) for d, k, a in items if not named_docs or d in named_docs)
            if len(matches) == 1 and matches[0][0] in discovered and " and " not in q:
                d, k, a = matches[0]
                val = text_at(self.docs[d], a)
                if len(val) <= 320:
                    return self.simple(d, "fieldLookup", val, [k, a])
        return None

    def locate(self, question, discovered):
        q = norm(question)
        if not FILE_RESULT.search(q) or not re.search(
            r"\b(?:contain\w*|mention\w*|stat(?:es|ed)|include\w*|records?)\b", q
        ):
            return None
        if re.search(r"\b(?:and|how many|how much|sum|average|field|column|worksheet|author|first|latest)\b", q):
            return None
        quoted = re.findall(r"""["“]([^"”]{5,240})["”]|(?<!\w)['‘]([^'’]{5,240})['’](?!\w)""", question)
        choices = [a or b for a, b in quoted]
        if not choices:
            choices = re.findall(r"(?<![\w.])-?\d+\.\d+(?![\w.])", question)
        if len(choices) != 1 or len(choices[0]) < 5:
            return None
        literal = choices[0]
        words = re.findall(r"\w{3,}", literal.casefold())
        candidates = min((self.quote_terms[w] for w in words), key=len, default=range(len(self.docs)))
        pat = quote_pattern(literal)
        hits = []
        for d in candidates:
            if self.docs[d]["status"] == "opaque":
                continue
            m = pat.search(self.docs[d]["text"])
            if m:
                hits.append((d, m.start(), m.end()))
            if len(hits) > 1:
                return None
        if not hits or hits[0][0] not in discovered:
            return None
        d, a, b = hits[0]
        if any(pat.search(doc["text"]) for i, doc in enumerate(self.docs) if i != d and doc["status"] != "opaque"):
            return None
        doc = self.docs[d]
        proof = dict(
            operation="locateQuote",
            source=doc["id"],
            revision=doc["revision"],
            literal=literal,
            start=a,
            end=b,
            valuesSHA256=digest(doc["text"][a:b]),
        )
        return self.result(d, "locateQuote", Path(doc["title"]).name, proof, [(a, b)])

    def simple(self, d, op, answer, atoms):
        doc = self.docs[d]
        proof = dict(
            source=doc["id"],
            revision=doc["revision"],
            operation=op,
            locations=[a["location"] for a in atoms],
            valuesSHA256=digest([text_at(doc, a) for a in atoms]),
        )
        return self.result(d, op, answer, proof, [(a["start"], a["end"]) for a in atoms])

    def operate(self, q, g, explicit_file, explicit_sheet):
        d = g.document
        doc = self.docs[d]
        row_count = bool(ROW_COUNT.search(q))
        if LIST_FIELDS.search(q) and not row_count and (explicit_file or explicit_sheet):
            op = "countFields" if "how many" in norm(q) else "listFields"
            headers = [
                a
                for a in doc["atoms"]
                if a["kind"] == "table_header"
                and a["location"].get("sheet") == g.sheet
                and a["location"].get("row") == g.header_row
            ]
            if len(headers) != len(g.headers):
                return None
            if len({a["location"].get("column") for a in headers}) != len(headers):
                return None
            return self.simple(d, op, len(g.headers) if op == "countFields" else list(g.headers), headers)
        if not row_count and re.search(r"\b(?:columns|headers|fields)\b", q):
            return None
        if g.ambiguous_formula:
            return None
        explicit_filter = FILTER_WORD.search(q) or re.search(
            r"\b(?:in|during|since|through)\s+(?:19|20)\d{2}\b", q, re.I
        )
        nonempty = re.search(r"\bnon[ -]?empty\b", q, re.I)
        if nonempty:
            columns = [i for i, h in enumerate(g.headers) if named(norm(q), h)]
            if not row_count or len(columns) != 1:
                return None
            plan = {"op": "countRows", "filters": [{"column": columns[0], "operator": "neq", "value": ""}]}
        else:
            if re.search(
                r"\b(?:rows|records|entries)\s+(?:contain|match|have|start|end"
                r"|are (?!in\b|there\b|listed\b|recorded\b|present\b))",
                q,
                re.I,
            ):
                return None
            plan = g.get_plan(q, row_count and not explicit_filter)
        if not plan:
            return None
        op = plan["op"]
        metric = plan.get("orderBy", plan.get("column"))
        if metric is not None and not (explicit_file or explicit_sheet) and not named(norm(q), g.headers[metric]):
            return None
        if op == "countRows" and not row_count and not plan.get("filters"):
            # Entity counts must say what distinguishes one entity from one physical source record.
            return None
        if explicit_filter and not plan.get("filters"):
            return None
        return self.evaluate_plan(g, plan, with_filename=bool(FILE_RESULT.search(q)))

    def evaluate_plan(self, g, plan, *, with_filename=False):
        from demo.library_transfer.verified_table_ops.operation import validate

        if not validate(g.table, plan) or g.ambiguous_formula:
            return None
        d = g.document
        doc = self.docs[d]
        op = plan["op"]
        if op in ("avg", "sum", "max", "min") and len(g.projected_formats[plan["column"]]) > 1:
            return None
        evaluated = execute(g.table, plan)
        if not evaluated.get("certificate") or not evaluated["answer"]:
            return None
        answer = evaluated["answer"]
        if len(answer) == 1:
            answer = answer[0]
            if op in ("avg", "sum", "max", "min", "countRows", "countDistinct"):
                try:
                    answer = int(answer) if re.fullmatch(r"-?\d+", str(answer)) else float(answer)
                except ValueError:
                    pass
        receipt = evaluated["receipt"]
        proof = dict(
            source=doc["id"],
            revision=doc["revision"],
            sheet=g.sheet,
            headerRow=g.header_row,
            columns=list(g.headers),
            firstRow=g.numbers[0],
            lastRow=g.numbers[-1],
            rows=len(g.numbers),
            operation=op,
            expression=plan,
            column=plan.get("column"),
            predicate=plan.get("filters", []),
            units=g.projected_formats[plan["column"]] if "column" in plan else [],
            valuesSHA256=digest(dict(data=g.table.rows, columns=g.headers, rows=g.numbers)),
            matchCount=len(receipt["matchingRows"]),
        )
        if with_filename:
            answer = {"file": Path(doc["title"]).name, "value": answer}
        # A packet needs evidence for the whole row inventory for an exhaustive operation. It can establish
        # individual operands through the original contiguous span from the header through the final row.
        starts = [
            a["start"]
            for a in doc["atoms"]
            if a["kind"] == "table_header"
            and a["location"].get("row") == g.header_row
            and a["location"].get("sheet") == g.sheet
        ]
        ends = [b for _, b in g.operands.values()]
        return self.result(d, op, answer, proof, [(min(starts), max(ends))])

    def result(self, d, method, answer, proof, ranges):
        return dict(method=method, answer=answer, sourceIds=[self.docs[d]["id"]], proof=proof, ranges=ranges, doc=d)


def reopen(catalog, proposal):
    """Rebind a compact result to verified original source locations without reinterpreting the question."""
    p = proposal["proof"]
    ids = [i for i, d in enumerate(catalog.docs) if d["id"] == p["source"] and d["revision"] == p["revision"]]
    if len(ids) != 1:
        raise ValueError("Source or revision does not exist in this library")
    d = ids[0]
    doc = catalog.docs[d]
    if p["operation"] != proposal["method"] or proposal["sourceIds"] != [doc["id"]]:
        raise ValueError("Proposed operation or source identity differs")
    if p["operation"] == "locateQuote":
        value = Path(doc["title"]).name
        bit = doc["text"][p["start"] : p["end"]]
        if not quote_pattern(p["literal"]).fullmatch(bit):
            raise ValueError("Source does not contain the cited literal")
        matches = digest(bit) == p["valuesSHA256"] and not any(
            quote_pattern(p["literal"]).search(other["text"])
            for i, other in enumerate(catalog.docs)
            if i != d and other["status"] != "opaque"
        )
    elif "locations" in p:
        mapped = {wire(a["location"]): a for a in doc["atoms"]}
        atoms = [mapped[wire(loc)] for loc in p["locations"]]
        vals = [text_at(doc, a) for a in atoms]
        if p["operation"] == "fieldLookup":
            if (
                len(atoms) != 2
                or atoms[0]["kind"] != "key"
                or atoms[1]["kind"] != "value"
                or atoms[0]["id"] not in atoms[1]["context"]
            ):
                raise ValueError("Invalid source field")
            value = vals[1]
        elif p["operation"] in ("listSheets", "countSheets", "listFields", "countFields"):
            expected = "sheet" if p["operation"].endswith("Sheets") else "table_header"
            if not atoms or any(a["kind"] != expected for a in atoms):
                raise ValueError("Invalid native field location")
            if expected == "sheet" and [a["id"] for _, a in catalog.sheets[d]] != [a["id"] for a in atoms]:
                raise ValueError("Incomplete worksheet list")
            if expected == "table_header":
                first = atoms[0]["location"]
                candidates = [
                    g
                    for g in catalog.grids
                    if g.document == d
                    and g.sheet == first.get("sheet")
                    and g.header_row == first["row"]
                    and list(g.headers) == vals
                ]
                if len(candidates) != 1:
                    raise ValueError("Incomplete or ambiguous native header list")
            value = vals if p["operation"].startswith("list") else len(vals)
        else:
            raise ValueError("Unknown original source operation")
        matches = digest(vals) == p["valuesSHA256"]
    else:
        candidates = [
            g
            for g in catalog.grids
            if g.document == d
            and g.sheet == p["sheet"]
            and g.header_row == p["headerRow"]
            and list(g.headers) == p["columns"]
        ]
        if len(candidates) != 1:
            raise ValueError("Native table has changed")
        grid = candidates[0]
        result = execute(grid.table, p["expression"])
        if not result.get("certificate") or p["expression"]["op"] != p["operation"]:
            raise ValueError("Original operands do not support the operation")
        vals = result["answer"]
        answer = proposal["answer"]
        if isinstance(answer, dict):
            if answer["file"] != Path(doc["title"]).name:
                raise ValueError("Result names the wrong original file")
            answer = answer["value"]
        value = vals[0] if len(vals) == 1 else vals
        if type(answer) in (int, float):
            value = type(answer)(value)
        expected_units = grid.projected_formats[p["column"]] if p["column"] is not None else []
        matches = (
            digest(dict(data=grid.table.rows, columns=grid.headers, rows=grid.numbers)) == p["valuesSHA256"]
            and p["rows"] == len(grid.numbers)
            and p["firstRow"] == grid.numbers[0]
            and p["lastRow"] == grid.numbers[-1]
            and p["matchCount"] == len(result["receipt"]["matchingRows"])
            and p["column"] == p["expression"].get("column")
            and p["predicate"] == p["expression"].get("filters", [])
            and list(p["units"]) == list(expected_units)
        )
        if isinstance(proposal["answer"], dict):
            value = dict(file=Path(doc["title"]).name, value=value)
    if not matches or value != proposal["answer"]:
        raise ValueError("Result disagrees with verified original records")
    return True
