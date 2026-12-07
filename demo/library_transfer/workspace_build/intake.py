"""Source-only, revision-checked extraction of independently addressable original file content."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from collections import Counter, defaultdict
from datetime import date
from datetime import time as clock_time
from pathlib import Path

import openpyxl
from lxml import etree

RECORDS = Path("records/library-transfer-20261206")
RAW = Path("/private/tmp/library-public-bench/worksurface/input")
NATIVE = {"doc": "docx", "xls": "xlsx", "ppt": "pptx"}
CODE = {".py", ".java", ".js", ".ts", ".c", ".cpp", ".h", ".sh", ".sql", ".xml", ".yaml", ".yml"}
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"
PRES = "http://schemas.openxmlformats.org/presentationml/2006/main"
KEY = re.compile(r"^(\s*)([\w][\w .()/'’\-]{0,45}?)(\s*[:：]\s+)(\S.*)$")
ATX = re.compile(r"^ {0,3}(#{1,6})[ \t]+\S")
RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def decode(data):
    for encoding in ["utf-16"] if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ["utf-8-sig", "cp1252"]:
        try:
            s = data.decode(encoding)
            if "\x00" not in s:
                return s
        except UnicodeError:
            continue
    raise ValueError("Unrecognized binary or unsupported text encoding")


class Builder:
    def __init__(self):
        self.atoms = []
        self.notes = []

    def add(self, val, loc, kind, ctx=()):
        if val is None or not str(val).strip():
            return None
        aid = f"a{len(self.atoms) + 1}"
        self.atoms.append(
            dict(id=aid, text=str(val), location=loc, kind=kind, context=list(dict.fromkeys(x for x in ctx if x)))
        )
        return aid


def text_file(out, data, suffix):
    text = decode(data)
    lines = text.splitlines(keepends=True)
    path = {}
    fence = None
    columns = None
    offset = 0
    for i, raw in enumerate(lines):
        body = raw.rstrip("\r\n")
        loc = dict(type="text", line=i + 1, start=offset, end=offset + len(body))
        offset += len(raw)
        if not body.strip():
            columns = None
            continue
        ctx = list(path.values())
        if suffix in CODE:
            out.add(body, loc, "code")
            continue
        if suffix in {".txt", ".md"} and not fence:
            heading = re.match(
                r"^(chapter|section|part|appendix)\s+(?:[0-9]+(?:\.[0-9]+)*|[IVXLC]+|[A-Z])(?:[.:)–— -]+)\S", body, re.I
            )
            if heading and len(body) <= 130:
                path = {1: out.add(body, loc, "heading")}
                columns = None
                continue
        if suffix == ".md":
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})", body)
            if fence or marker:
                out.add(body, loc, "code", ctx)
                if marker and (not fence or (marker[1][0] == fence[0] and len(marker[1]) >= len(fence))):
                    fence = None if fence else marker[1]
                continue
            heading = ATX.match(body)
            depth = len(heading[1]) if heading else 0
            if not depth and i + 1 < len(lines) and body.strip() and len(body) <= 140:
                under = re.fullmatch(r" {0,3}(=+|-+)\s*", lines[i + 1].rstrip("\r\n"))
                if under and not re.fullmatch(r"[= -]+", body):
                    depth = 1 if under[1][0] == "=" else 2
            if depth:
                path = {level: ident for level, ident in path.items() if level < depth}
                path[depth] = out.add(body, loc, "heading", path.values())
                columns = None
                continue
            if "|" in body and "\\|" not in body and "`" not in body:
                is_header = i + 1 < len(lines) and RULE.match(lines[i + 1].strip())
                if is_header or columns is not None:
                    if RULE.match(body):
                        continue
                    spans = [m for m in re.finditer(r"[^|]+", body)]
                    if is_header:
                        columns = {}
                    if is_header or len(spans) == len(columns):
                        row_first = None
                        for j, m in enumerate(spans, 1):
                            if not m[0].strip():
                                continue
                            a = dict(
                                loc, start=loc["start"] + m.start(), end=loc["start"] + m.end(), row=i + 1, column=j
                            )
                            aid = out.add(
                                m[0],
                                a,
                                "table_header" if is_header else "cell",
                                ctx if is_header else [*ctx, columns.get(j), row_first],
                            )
                            if is_header:
                                columns[j] = aid
                            elif j == 1:
                                row_first = aid
                        continue
            columns = None
        field = None if body.lstrip().startswith(("http://", "https://")) else KEY.match(body)
        if field:
            key = out.add(
                field[2], dict(loc, start=loc["start"] + field.start(2), end=loc["start"] + field.end(2)), "key", ctx
            )
            out.add(
                field[4],
                dict(loc, start=loc["start"] + field.start(4), end=loc["start"] + field.end(4)),
                "value",
                [*ctx, key],
            )
        else:
            out.add(body, loc, "line", ctx)


def csv_file(out, data, delimiter):
    rows = list(csv.reader(io.StringIO(decode(data), newline=""), delimiter=delimiter))
    headings = {}
    if len(rows) > 1 and len(rows[0]) > 1 and len(set(rows[0])) == len(rows[0]):
        header = all(0 < len(x.strip()) <= 90 and any(c.isalpha() for c in x) for x in rows[0])
        header = header and len(rows[0]) == len(rows[1])
    else:
        header = False
    for r, row in enumerate(rows, 1):
        first = None
        for c, val in enumerate(row, 1):
            is_header = header and r == 1
            loc = dict(type="csv", row=r, column=c, delimiter=delimiter)
            aid = out.add(
                val, loc, "table_header" if is_header else "cell", [] if is_header else [headings.get(c), first]
            )
            if is_header:
                headings[c] = aid
            elif c == 1:
                first = aid


def json_file(out, data):
    """Keep each actual key/value token address, including duplicate keys and scalar spelling."""
    text = decode(data)
    tokens = list(re.finditer(r'"(?:[^"\\]|\\.)*"|true|false|null|[-+0-9.eE]+|[\[\]{}:,]', text))
    json.loads(text)  # validate whole raw input, including characters between matches

    def visit(i, parts, labels):
        m = tokens[i]

        def loc(token, role):
            pointer = "".join("/" + str(k).replace("~", "~0").replace("/", "~1") for k in parts)
            return dict(type="json", pointer=pointer, role=role, start=token.start(), end=token.end())

        if m[0] == "{":
            i += 1
            while tokens[i][0] != "}":
                key = tokens[i]
                name = json.loads(key[0])
                keyloc = loc(key, "key")
                keyloc["pointer"] += "/" + name.replace("~", "~0").replace("/", "~1")
                aid = out.add(name, keyloc, "key", labels)
                i = visit(i + 2, [*parts, name], [*labels, aid])
                if tokens[i][0] == ",":
                    i += 1
            return i + 1
        if m[0] == "[":
            i += 1
            j = 0
            while tokens[i][0] != "]":
                i = visit(i, [*parts, j], labels)
                j += 1
                if tokens[i][0] == ",":
                    i += 1
            return i + 1
        value = json.loads(m[0]) if m[0].startswith('"') else m[0]
        out.add(value, loc(m, "value"), "value", labels)
        return i + 1

    visit(0, [], [])


def scalar(value):
    if isinstance(value, (date, clock_time)):
        return value.isoformat()
    if hasattr(value, "text"):
        return str(value.text)
    return str(value)


def native_header_rows(sheet, rows):
    """Authored table/filter first row; otherwise one well-supported header after the preamble."""
    confirmed = {}
    for ref in [t.ref for t in sheet.tables.values() if t.headerRowCount != 0] + [sheet.auto_filter.ref]:
        if ref:
            a, b, c, bottom = openpyxl.utils.range_boundaries(ref)
            for col in range(a, c + 1):
                confirmed[b, col] = ("declared", bottom)
    if confirmed:
        return confirmed
    order = sorted(rows)
    for index, r in enumerate(order[:12]):
        if index + 1 >= len(order) or order[index + 1] != r + 1:
            continue
        cells = rows[r]
        later = {c.column: c for c in rows[r + 1]}
        if len(cells) < 2 or len({c.value for c in cells if isinstance(c.value, str)}) != len(cells):
            continue
        if any(c.data_type == "f" or len(c.value) > 100 or "\n" in c.value for c in cells):
            continue
        paired = [(c, later[c.column]) for c in cells if c.column in later]
        if len(paired) < max(2, (len(cells) + 1) // 2):
            continue
        styled = sum(c.has_style and c.style_id != d.style_id for c, d in paired)
        typed = sum(d.data_type in {"n", "d", "b"} for _, d in paired)
        if styled >= 0.75 * len(paired) or typed >= 0.5 * len(paired):
            last = r
            for next_row in order[index + 1 :]:
                if next_row != last + 1 or len(rows[next_row]) < 2:
                    break
                last = next_row
            return {(r, c.column): ("style-or-type-transition", last) for c in cells}
    return confirmed


def xlsx_file(out, data):
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    vals = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    for sheet in wb.worksheets:
        root = dict(type="sheet", sheet=sheet.title)
        sid = out.add(sheet.title, root, "sheet")
        rows = defaultdict(list)
        for cell in sheet._cells.values():  # native sparse coordinates; styled XFD columns can be empty
            if cell.value is not None:
                rows[cell.row].append(cell)
        hdr = native_header_rows(sheet, rows)
        headers = {}
        for r in sorted(rows):
            items = sorted(rows[r], key=lambda c: c.column)
            row_label = None
            for j, c in enumerate(items):
                native = vals[sheet.title][c.coordinate].value if c.data_type == "f" else c.value
                cached = c.data_type == "f" and native is not None
                val = c.value if native is None else native
                loc = dict(
                    type="cell",
                    sheet=sheet.title,
                    row=r,
                    column=c.column,
                    cell=c.coordinate,
                    numberFormat=c.number_format,
                    dataType=c.data_type,
                    cached=cached,
                )
                if (r, c.column) in hdr:
                    loc["headerEvidence"], bottom = hdr[(r, c.column)]
                    aid = out.add(scalar(val), loc, "table_header", [sid])
                    headers[c.column] = (aid, bottom)
                else:
                    heading, bottom = headers.get(c.column, (None, 0))
                    aid = out.add(scalar(val), loc, "cell", [sid, heading if r <= bottom else None, row_label])
                    if j == 0 and isinstance(val, str) and len(val) < 140 and len(items) > 1:
                        row_label = aid
    wb.close()
    vals.close()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        cn = "http://schemas.openxmlformats.org/drawingml/2006/chart"
        parts = sorted(p for p in archive.namelist() if re.fullmatch(r"xl/(charts/chart|drawings/drawing)\d+\.xml", p))
        for part in parts:
            root = xml(archive.read(part))
            for i, elem in enumerate(root.iter()):
                if elem.tag not in {f"{{{DRAW}}}t", f"{{{cn}}}v"} or not (elem.text or "").strip():
                    continue
                loc = dict(type="graphicText", part=part, element=i)
                out.add(elem.text, loc, "chart_text" if "/charts/" in part else "drawing_text")
        media = sum(p.startswith("xl/media/") and not p.endswith("/") for p in archive.namelist())
        if media:
            out.notes.append(
                f"{media} embedded media objects retained in the original. Pixel contents outside text coverage."
            )


def xml(data):
    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def word_text(p):
    fragments = []
    for e in p.iter():
        if e.tag in (f"{{{WORD}}}t", f"{{{WORD}}}delText") and not any(
            a.tag == f"{{{WORD}}}del" for a in e.iterancestors()
        ):
            fragments.append(e.text or "")
        elif e.tag in (f"{{{WORD}}}br", f"{{{WORD}}}cr", f"{{{WORD}}}tab"):
            fragments.append("\t" if e.tag.endswith("}tab") else "\n")
    return "".join(fragments)


def word_file(out, data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = ["word/document.xml"] + sorted(
            p for p in z.namelist() if re.fullmatch(r"word/(header\d+|footer\d+|footnotes|endnotes).xml", p)
        )
        if any(p.startswith("word/media/") for p in z.namelist()):
            out.notes.append("Embedded images retained in original; image pixels outside text coverage.")
        for part in parts:
            root = xml(z.read(part))
            q = {"w": WORD}
            path = {}
            headers = {}
            row_label = {}
            for i, p in enumerate(root.iter(f"{{{WORD}}}p")):
                if any(a.tag == f"{{{WORD}}}p" for a in p.iterancestors()):
                    continue
                val = word_text(p)
                if not val.strip():
                    continue
                loc = dict(type="word", part=part, paragraph=i)
                table = p.xpath("ancestor::w:tbl[1]", namespaces=q)
                pstyle = p.xpath("./w:pPr/w:pStyle/@w:val", namespaces=q)
                level = p.xpath("./w:pPr/w:outlineLvl/@w:val", namespaces=q)
                match = re.fullmatch(r"heading[ _-]?(\d+)", pstyle[0], re.I) if pstyle else None
                if table:
                    row = p.xpath("ancestor::w:tr[1]", namespaces=q)[0]
                    cell = p.xpath("ancestor::w:tc[1]", namespaces=q)[0]
                    column = (
                        sum(
                            int((prev.xpath("./w:tcPr/w:gridSpan/@w:val", namespaces=q) or ["1"])[0])
                            for prev in cell.itersiblings(preceding=True)
                            if prev.tag == f"{{{WORD}}}tc"
                        )
                        + 1
                    )
                    ri = sum(e.tag == f"{{{WORD}}}tr" for e in row.itersiblings(preceding=True)) + 1
                    table_path = root.getroottree().getpath(table[0])
                    loc.update(row=ri, column=column, table=table_path)
                    header = bool(row.xpath("./w:trPr/w:tblHeader[not(@w:val='0' or @w:val='false')]", namespaces=q))
                    aid = out.add(
                        val,
                        loc,
                        "table_header" if header else "cell",
                        [*path.values(), headers.get((table_path, column)), row_label.get((table_path, ri))],
                    )
                    if header:
                        headers[(table_path, column)] = aid
                    elif column == 1 and len(val) < 140:
                        row_label.setdefault((table_path, ri), aid)
                elif level or match:
                    depth = int(level[0]) + 1 if level else int(match[1])
                    path = {k: v for k, v in path.items() if k < depth}
                    path[depth] = out.add(val, loc, "heading", path.values())
                else:
                    out.add(val, loc, "paragraph", path.values())


def pptx_file(out, data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = sorted(
            [p for p in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+.xml", p)],
            key=lambda p: int(re.search(r"(\d+)\.xml", p)[1]),
        )
        if not parts:
            out.notes.append("OPC package contains no presentation slide part.")
        for part in parts:
            root = xml(z.read(part))
            title = None
            for i, p in enumerate(root.iter(f"{{{DRAW}}}p")):
                body = "".join(e.text or "" for e in p.iter(f"{{{DRAW}}}t"))
                shape = p.xpath("ancestor::p:sp[1]", namespaces={"p": PRES})
                h = bool(
                    shape
                    and shape[0].xpath(
                        "./p:nvSpPr/p:nvPr/p:ph[@type='title' or @type='ctrTitle']", namespaces={"p": PRES}
                    )
                )
                loc = dict(type="slide", part=part, paragraph=i)
                aid = out.add(body, loc, "heading" if h else "paragraph", [title])
                if h:
                    title = aid


def native_format(data, ext):
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
        for part, kind in [
            ("xl/workbook.xml", "xlsx"),
            ("word/document.xml", "docx"),
            ("ppt/presentation.xml", "pptx"),
        ]:
            if part in names:
                return kind
        return "opc" if "[Content_Types].xml" in names else "zip"
    return ext


def converted(raw_path, target, directory):
    binary = shutil.which("soffice")
    if not binary:
        raise ValueError("Local LibreOffice unavailable for legacy binary")
    profile = (directory / "profile").resolve()
    # Explicitly disable macros in the isolated user profile before opening any document.
    user = profile / "user"
    user.mkdir(parents=True)
    (user / "registrymodifications.xcu").write_text(
        '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
        '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
        '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item></oor:items>'
    )
    sub = subprocess.run(
        [
            binary,
            "-env:UserInstallation=" + profile.as_uri(),
            "--headless",
            "--norestore",
            "--nodefault",
            "--convert-to",
            target,
            "--outdir",
            str(directory),
            str(raw_path.resolve()),
        ],
        capture_output=True,
        timeout=65,
    )
    dest = directory / (raw_path.stem + "." + target)
    if sub.returncode or not dest.is_file():
        raise ValueError("Local LibreOffice legacy conversion failed")
    return dest.read_bytes()


def extract_file(record, raw_path):
    raw_path = Path(raw_path)
    raw = raw_path.read_bytes()
    revision = digest(raw)
    if revision != record["sha256"] or len(raw) != record["bytes"]:
        raise ValueError("Input manifest digest/length mismatch")
    ext = raw_path.suffix.lower()
    fmt = native_format(raw, ext[1:])
    out = Builder()
    errors = []
    method = fmt
    try:
        data = raw
        if fmt in NATIVE and raw.startswith(b"\xd0\xcf\x11\xe0"):
            with tempfile.TemporaryDirectory() as tmp:
                data = converted(raw_path, NATIVE[fmt], Path(tmp))
            method = "libreoffice-to-" + NATIVE[fmt]
            fmt = NATIVE[fmt]
            out.notes.append(
                "Legacy binary projected locally. Addresses refer to converted coordinates of this original revision."
            )
        if fmt == "xlsx":
            xlsx_file(out, data)
        elif fmt == "docx":
            word_file(out, data)
        elif fmt == "pptx" or (fmt == "opc" and ext == ".ppt"):
            pptx_file(out, data)
        elif fmt == "json":
            json_file(out, data)
        elif fmt in ("csv", "tsv"):
            csv_file(out, data, "," if fmt == "csv" else "\t")
        else:
            text_file(out, data, ext)
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        UnicodeError,
        subprocess.SubprocessError,
        etree.XMLSyntaxError,
        zipfile.BadZipFile,
        csv.Error,
    ) as e:
        errors.append(type(e).__name__ + ": " + str(e))
        out.atoms.clear()  # the entire failed file remains in the denominator
    status = "readable" if out.atoms else "opaque"
    return dict(
        id=record["source_id"],
        title=Path(record["path"]).name,
        path=record["path"],
        revision=revision,
        format=ext[1:],
        method=method,
        status=status,
        atoms=out.atoms,
        notes=out.notes,
        errors=errors,
    )


def ingest_manifest(manifest_path, raw_root, dest):
    manifest = json.loads(Path(manifest_path).read_bytes())
    started = time.perf_counter()
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    records = []
    for record in manifest["files"]:
        src = (Path(raw_root) / record["path"]).resolve()
        if not src.is_relative_to(Path(raw_root).resolve()):
            raise ValueError("Path escaped the source root")
        payload = extract_file(record, src)
        ids = set()
        for a in payload["atoms"]:
            assert a["id"] not in ids and set(a["context"]) <= ids
            ids.add(a["id"])
        data = wire(payload)
        compressed = gzip.compress(data, mtime=0)
        names = record["source_id"] + ".json.gz"
        tmp = dest / (names + ".tmp")
        tmp.write_bytes(compressed)
        tmp.replace(dest / names)
        records.append(
            dict(
                id=record["source_id"],
                path=record["path"],
                filename=names,
                revision=record["sha256"],
                bytes=record["bytes"],
                payloadSHA256=digest(data),
                gzipSHA256=digest(compressed),
                format=payload["format"],
                method=payload["method"],
                status=payload["status"],
                atoms=len(ids),
                kinds=dict(Counter(a["kind"] for a in payload["atoms"])),
                contextAtoms=sum(bool(a["context"]) for a in payload["atoms"]),
                errors=payload["errors"],
                notes=payload["notes"],
            )
        )
    result = dict(
        profile=manifest["profile"],
        files=records,
        inputManifestSHA256=digest(Path(manifest_path).read_bytes()),
        parserSHA256=digest(Path(__file__).read_bytes()),
        elapsedSeconds=round(time.perf_counter() - started, 3),
        coverage=dict(Counter(r["status"] for r in records)),
    )
    tmp = dest / "complete.tmp"
    tmp.write_bytes(wire(result))
    tmp.replace(dest / "complete.json")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("profile", choices=["product_manager", "backend_developer"])
    args = cli.parse_args()
    name = args.profile
    run = ingest_manifest(
        RECORDS / "worksurface-input" / (name + ".json"), RAW / name, RECORDS / "workspace-build" / name / "intake"
    )
    print(name, run["coverage"], sum(r["atoms"] for r in run["files"]))
