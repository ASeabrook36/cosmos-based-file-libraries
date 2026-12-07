"""Offer a single local library search with bounded, source-backed exact rows when the question identifies them."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

from .file_library_mcp import FileLibraryServer, covered
from .section_mcp import encoded, serve
from .table_lookup import LITERAL, normal
from .table_search import fiscal_years

MODES = ("passages", "library", "indexed")
MAX_MATCHES = 8
MAX_ADDITION_BYTES = 12000
MAX_ADDITION_RANGES = 32
WEAK = set(
    "a an the on of for with and as in at after before by from to per in column columns year years estimates "
    "number value values data date table sheet worksheet workbook file total count change annual percent new "
    "or sheet1 area state name key row code as is asof july april january december september".split()
)


POLICY = re.compile(
    r"\b(?:exceptions?|polic(?:y|ies)|permi(?:t|ts|tted|ssion)|must|prohibit\w*|waiv\w*|"
    r"procedures?|authori[sz]ed|approvals?|rules?)\b",
    re.I,
)


def field_aliases(keys):
    out = {}
    for labels in keys.index.headers.values():
        for raw in labels:
            f = normal(raw)
            if f not in keys.fields:
                continue
            display = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw)
            forms = {f, normal(display)}
            if f.replace(" ", "") in {"zip", "zipcode", "postalcode", "postcode"}:
                forms.update(("zip", "zip code", "postal code", "postcode"))
            for form in forms:
                out.setdefault(form, set()).add(f)
    return {k: next(iter(v)) for k, v in out.items() if len(v) == 1}


def explicit_key(query, keys, aliases):
    text = normal(query)
    found = set()
    for name, field in aliases.items():
        # Currency marks cannot join a field to a price. A nearby unrelated number cannot fill a missing key.
        named = r"(?<!\w)" + re.escape(name).replace(r"\ ", r"[\s_-]+") + r"s?(?!\w)"
        for marker in re.finditer(named, text):
            before, after = text[: marker.start()], text[marker.end() :]
            trailing = re.match(
                r"\s*(?:(?:of|is|no\.?|number)\s+)?[:=#'\"\x60\s]*(" + LITERAL.pattern + r")(?![%\w])", after
            )
            leading = re.search(r"(?<![$€£\w])(" + LITERAL.pattern + r")\s*['\"\x60]?\s*$", before)
            if leading and re.search(r"[$€£]\s*$", before[: leading.start(1)]):
                leading = None
            quoted = re.match(r"""\s*[:=#]?\s*["'`]([^"'`]{1,100})["'`]""", after)
            for m in (quoted, trailing, leading):
                if m and field in keys.names.get(m[1], ()):
                    found.add((field, m[1]))
    if len(found) != 1:
        return None
    field, value = found.pop()
    # A second requested value in the same named field makes a single automatic lookup ambiguous.
    literals = set(LITERAL.findall(text))
    if any(w != value and field in keys.names.get(w, ()) for w in literals):
        return None
    years = fiscal_years(query) | {int(y) for y in re.findall(r"\bfiscal\s+year\s+(\d{4})\b", text)}
    return field, value, tuple(sorted(years))


def grouped(owners, positions):
    groups = []
    for name, n in sorted(positions):
        owner = owners[name, n]
        if groups and owner is groups[-1][0] and n == groups[-1][2] + 1:
            groups[-1][2] = n
        else:
            groups.append([owner, n, n])
    return [o.evidence(a, b) for o, a, b in groups]


class IndexedServer(FileLibraryServer):
    def __init__(self, corpus, mode="indexed", max_calls=None):
        if mode not in MODES:
            raise ValueError("Unknown indexed library mode")
        self.mode = mode
        super().__init__(Path(corpus), "search" if mode == "passages" else "library", max_calls)
        self.aliases = field_aliases(self.keys) if mode == "indexed" and self.keys else {}
        self.scopes = {}
        if mode == "indexed" and self.grid:
            from .worksheet_grid_mcp import words

            for doc, g in self.grid.grids.items():
                title = " ".join(self.grid.owners[doc, n].document.lines[n - 1] for n in g["titleRows"])
                names = set(words(Path(g["workbook"]).stem + " " + g["worksheet"]))
                text = set(words(title + " " + " ".join(self.grid.cells[doc].values())))
                self.scopes[doc] = {w for w in (names | text) if w.isalpha() and len(w) > 2}
        self.preambles = {}

    def _native_preamble(self, name):
        if name in self.preambles:
            return self.preambles[name]
        base = self.corpus.parent / "provenance"
        path = base / (name + ".json.gz")
        if not path.is_file() or not (base / "manifest.json").is_file():
            return set()
        manifest = json.loads((base / "manifest.json").read_bytes())
        if manifest.get("schema") != "fli.native-library.v1":
            return set()
        meta = manifest["snapshots"].get(name, {})
        body = path.read_bytes()
        source = self.owners[name, 1].document
        if meta.get("sha256") != source.sha256 or hashlib.sha256(body).hexdigest() != meta.get("mapSHA256"):
            raise ValueError("Stale native worksheet coordinate map")
        profile = json.loads(gzip.decompress(body))
        if (profile.get("snapshot"), profile.get("snapshotSHA256")) != (name, source.sha256):
            raise ValueError("Native worksheet identity mismatch")
        self.preambles[name] = set()
        if profile["kind"] == "worksheet":
            self.preambles[name] = {
                (name, n)
                for lo, hi, *_, role, _profile in profile["ranges"]
                if role in {"title", "context", "header"}
                for n in range(lo, hi + 1)
            }
        return self.preambles[name]

    def _key_rows(self, query):
        hit = explicit_key(query, self.keys, self.aliases) if self.keys else None
        if not hit:
            return None
        field, value, years = hit
        if len(years) > 4:
            return None
        results = [self.keys.lookup(field, value, self.local, year=y) for y in years or (None,)]
        count = sum(r["match"]["matchedRows"] for r in results)
        if not count:
            return None
        args = {"field": field, "value": value}
        if len(years) == 1:
            args["fiscal_year"] = years[0]
        summary = {
            "kind": "printed_identifier",
            "field": field,
            "value": value,
            "fiscalYears": list(years),
            "matchedRows": count,
            "matchesWithoutVerifiedFiscalYear": max(r["match"]["matchesWithoutVerifiedFiscalYear"] for r in results),
        }
        read_more = {"name": "lookup_rows", "arguments": args}
        if count > MAX_MATCHES:
            return summary, set(), {}, read_more
        sources = [s for r in results for s in r["sources"]]
        coords = covered(sources)
        for name in {s["document"] for s in sources}:
            coords.update(self._native_preamble(name))
        local = self.local.attachments(sources, query)
        coords.update(line.key for line, role, _ in local.values() if role == "local_effective_statement")
        details = {
            "rows": [
                {"rowCitation": e["rowCitation"], "columnsCitation": e["columnsCitation"]}
                for r in results
                for e in r["match"]["rows"]
            ]
        }
        return summary, coords, details, read_more

    def _grid_rows(self, query):
        if not self.grid:
            return None
        from .worksheet_grid_mcp import label_hits, words

        labels = {label for label in label_hits(query, self.grid.labels) if any(w.isalpha() for w in label)}
        if not labels:
            return None
        q = set(words(query)) - {w for label in labels for w in label}
        named = {
            doc
            for doc, g in self.grid.grids.items()
            if g["workbook"].casefold() in query.casefold() or doc.casefold() in query.casefold()
        }
        if re.search(r"\.xlsx(?:\.md)?\b", query, re.I) and not named:
            return None
        if (
            not named
            and POLICY.search(query)
            and not re.search(r"\b(?:worksheet|workbook|spreadsheet|table)\b", query, re.I)
        ):
            return None
        docs = set(named)
        if not docs:
            for doc, scope in self.scopes.items():
                shared = q & scope
                if (
                    shared - WEAK
                    or len(shared & WEAK - {"the", "and", "for", "in", "of", "to", "as", "on", "at", "by", "a"}) >= 2
                ):
                    docs.add(doc)
        rows = sorted({(d, n) for label in labels for d, n in self.grid.postings[label] if d in docs})
        if not rows:
            return None
        summary = {"kind": "printed_worksheet_row", "matchedRows": len(rows)}
        coords = set(rows)
        details = {"rows": [], "worksheets": {}}
        if len(rows) <= MAX_MATCHES:
            for name, n in rows:
                g = self.grid.grids[name]
                start, end = g["headerRows"]
                coords.update((name, i) for i in (*g["titleRows"], *range(start, end + 1), *g["dateRows"]))
                details["rows"].append({"rowCitation": f"{name}:L{n}-L{n}", "printedLabel": g["rowLabels"][str(n)]})
                details["worksheets"][name] = {
                    "workbook": g["workbook"],
                    "sheet": g["worksheet"],
                    "originalSHA256": g["workbookSHA256"],
                    "headerRows": [start, end],
                    "columnPaths": g["columnPaths"],
                }
        return summary, coords, details, {"name": "search_worksheet", "arguments": {"query": query}}

    def _local_context(self, query):
        if self.mode == "passages":
            return self.library.search(query)
        packet = super()._local_context(query)
        if self.mode != "indexed":
            return packet
        selected = self._key_rows(query) or self._grid_rows(query)
        if not selected:
            return packet
        summary, coords, details, optional = selected
        if summary["matchedRows"] <= MAX_MATCHES:
            extra = grouped(self.owners, coords - covered(packet["sources"]))
            addition = {"sources": extra, "indexedRows": {**summary, **details, "includedRows": summary["matchedRows"]}}
            if len(extra) <= MAX_ADDITION_RANGES and len(encoded(addition).encode()) <= MAX_ADDITION_BYTES:
                return {**packet, "sources": [*packet["sources"], *extra], "indexedRows": addition["indexedRows"]}
        return {**packet, "indexedRows": {**summary, "includedRows": 0, "readMore": optional}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--mode", choices=MODES, default="indexed")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--request", type=json.loads)
    args = parser.parse_args()
    try:
        server = IndexedServer(args.corpus, args.mode, args.max_calls)
        if args.list:
            print(encoded(server.tool_list()))
        elif args.request is not None:
            for item in args.request:
                print(encoded(server.call(item["name"], item["arguments"])))
        else:
            serve(server)
    except (OSError, ValueError, KeyError) as err:
        parser.exit(2, str(err) + "\n")


if __name__ == "__main__":
    main()
