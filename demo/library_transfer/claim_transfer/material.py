"""Use original publisher format records without exposing benchmark questions to the index compiler."""

import bisect
import json
import re
import tarfile
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from lxml import html

from demo.library_transfer.claim_evidence import search as frozen
from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import prepare as linked
from demo.library_transfer.linked_tables.reader import one_line
from demo.library_transfer.native_html import project as dom
from demo.library_transfer.natural_questions import prepare as nq

from .project import Binding, cell_row, locate_parts

OUT = study.RECORDS / "typed-claim-transfer"
MIXED = study.RECORDS / "mixed-relationships"
PUBLIC = study.RECORDS / "menu-public-files"
PANELS = ("A", "B", "Public40")
DATA = linked.DATA


def clean_nonoverlap(binding):
    # A native nested list/container can enclose another section or table. Keep the actionable inner or heading.
    priority = {"title": 0, "section": 1, "header_cell": 2, "cell": 2, "caption": 3, "list_item": 4}
    good = []
    starts = []
    for m in sorted(binding.marks, key=lambda m: (priority.get(m.kind, 5), m.end - m.start, m.start)):
        i = bisect.bisect_left(starts, m.start)
        if (i > 0 and good[i - 1].end > m.start) or (i < len(good) and good[i].start < m.end):
            binding.skipped["overlapping " + m.origin] += 1
            continue
        good.insert(i, m)
        starts.insert(i, m.start)
    kept = {(m.start, m.end) for m in good}
    for m in good:
        m.parents = tuple(span for span in m.parents if span in kept)
    binding.marks = good


def table_source(binding, record):
    raw = (linked.CACHE / (record["tableBlob"] + ".json")).read_bytes()
    assert linked.git_blob(raw) == record["tableBlob"]
    t = json.loads(raw)
    rowvals = [[one_line(x[0]) for x in row] for row in [t["header"], *t["data"]]]
    lines = [one_line(t[k]) for k in ("title", "section_title", "intro", "section_text")] + [
        " | ".join(r) for r in rowvals
    ]
    assert "\n".join(lines) == binding.text
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    binding.add(0, len(lines[0]), "title", "native table title")
    binding.add(offsets[1], offsets[1] + len(lines[1]), "section", "native table section", 1)
    binding.grid(
        "publisher-declared table header",
        [cell_row(offsets[i + 4], row, [i == 0] * len(row)) for i, row in enumerate(rowvals)],
    )


def research(binding, r):
    parts = [r["title"], "Abstract", r["abstract"]]
    heads = [(0, "title", ()), (1, "section", ("Abstract",))]
    for sec in r["full_text"]:
        name = sec["section_name"] or ""
        i = len(parts)
        parts.extend([name, *sec["paragraphs"]])
        if name:
            heads.append((i, "section", tuple(name.split(" ::: "))))
    caps = []
    for im in r["figures_and_tables"]:
        if im["caption"]:
            caps.append(len(parts))
            parts.append(im["caption"])
    spans = locate_parts(parts, binding.text)
    for i, kind, path in heads:
        binding.add(*spans[i], kind, "published paper structure", max(1, len(path)), path=path)
    for i in caps:
        binding.add(*spans[i], "caption", "published paper caption")


def finance(binding, r):
    rows = r["table"]["table"]
    lines = [" | ".join(row) for row in rows]
    parts = lines + [p["text"] for p in r["paragraphs"]]
    locations = locate_parts(parts, binding.text)
    binding.grid(
        "financial grid first-row positional context",
        [cell_row(locations[i][0], v, [i == 0] * len(v)) for i, v in enumerate(rows)],
    )


def government(binding, r):
    assert r["doc_text"] == binding.text
    for v in r["spans"].values():
        tag = v["tag"]
        heading = re.fullmatch(r"h([1-6])", tag)
        if not heading and tag not in ("li", "caption", "figcaption"):
            continue
        start, end = v["start_sp"], v["end_sp"]
        if binding.text[start:end] != v["text_sp"]:
            binding.skipped["unmatched native government position"] += 1
            continue
        binding.add(
            start,
            end,
            "section" if heading else "list_item" if tag == "li" else "caption",
            "original agency " + tag,
            int(heading[1]) if heading else 0,
        )
    clean_nonoverlap(binding)


def wiki_revision(binding, doc):
    t = doc["tokens"]
    text, positions, _ = nq.project(t)
    assert text == binding.text
    stack = []
    tables = []
    cells = []
    nonrectangular = set()
    headings = []
    lists = []
    current_table = -1
    current_row = -1
    target = {"H1", "H2", "H3", "H4", "H5", "H6", "TD", "TH", "TR", "TABLE", "LI", "CAPTION"}
    for i, (token, is_html) in enumerate(zip(t["token"], t["is_html"], strict=True)):
        if not is_html:
            continue
        m = nq.TAG.match(token)
        tag = m[1].upper() if m else ""
        if tag not in target:
            continue
        if not token.startswith("</"):
            if tag == "TABLE":
                tables.append([])
                current_table = len(tables) - 1
                current_row = -1
            elif tag == "TR" and current_table >= 0:
                tables[current_table].append([])
                current_row = len(tables[current_table]) - 1
            if tag in ("TD", "TH") and re.search(
                r"(?:rowspan|colspan)\s*=\s*[\"\']?(?!1(?:[\"\' >]|$))\d+", token, re.I
            ):
                nonrectangular.add(current_table)
            stack.append((tag, i, current_table, current_row))
            continue
        j = next((k for k in range(len(stack) - 1, -1, -1) if stack[k][0] == tag), None)
        if j is None:
            continue
        _, start, tab, row = stack[j]
        del stack[j:]
        if tag in ("TABLE", "TR"):
            table = next((v for v in reversed(stack) if v[0] == "TABLE"), None)
            current_table = table[2] if table else -1
            tr = next((v for v in reversed(stack) if v[0] == "TR" and v[2] == current_table), None)
            current_row = tr[3] if tr else -1
            continue
        present = [v for v in positions[start + 1 : i] if v]
        if not present:
            continue
        a, b = present[0][0], present[-1][1]
        if tag in ("TD", "TH") and tab >= 0 and row >= 0:
            tabs = tables[tab][row]
            tabs.append((a, b, tag == "TH", len(tabs)))
            cells.append((a, b))
        elif tag.startswith("H"):
            headings.append((a, b, int(tag[1])))
        elif tag == "LI":
            lists.append((a, b))
        elif tag == "CAPTION":
            binding.add(a, b, "caption", "native HTML caption")
    # Nested grids retain their original prose and headings. Their cell relationships are ambiguous.
    cell_sorted = sorted(cells)
    if any(a < prev[1] for prev, (a, _) in zip(cell_sorted, cell_sorted[1:], strict=False)):
        binding.skipped["nested HTML table grid"] += 1
    else:
        for num, rows in enumerate(tables):
            if num in nonrectangular:
                binding.skipped["merged HTML cell geometry"] += 1
                continue
            binding.grid("native HTML cell role", rows)
    for a, b, d in headings:
        binding.add(a, b, "section", "native HTML heading", d)
    for a, b in lists:
        binding.add(a, b, "list_item", "native HTML list item")
    clean_nonoverlap(binding)


def revision_docs(panel):
    rows = study.read(MIXED / "interference-selection.json")["groups"][panel]
    lookup = defaultdict(dict)
    for r in rows:
        lookup[r["file"]][r["index"]] = r["upstream"]
    found = {}
    for file, want in lookup.items():
        src = pq.ParquetFile(DATA / file)
        offset = 0
        for g in range(src.num_row_groups):
            n = src.metadata.row_group(g).num_rows
            needed = [k for k in want if offset <= k < offset + n]
            if needed:
                block = src.read_row_group(g, columns=["id", "document"])
                for idx in needed:
                    x = block.slice(idx - offset, 1).to_pylist()[0]
                    assert str(x["id"]) == str(want[idx])
                    found[str(x["id"])] = x["document"]
            offset += n
    return found


def public_pages():
    manifest = study.read(PUBLIC / "selection.json")["sources"]
    pages = []
    for doc, m in manifest.items():
        raw = (PUBLIC / "corpus" / doc).read_bytes()
        assert study.qc.digest(raw) == m["sha256"]
        text = raw.decode()
        binding = Binding(doc, m["title"], text)
        if m["family"] == "government":
            p = PUBLIC / "official-html" / (Path(doc).stem + ".html")
            lines, nodes, hsh = dom.project(p)
            assert nodes == m["dom"] and hsh == m["htmlSHA256"] and "\n".join(lines) + "\n" == text
            tree = html.document_fromstring(p.read_bytes())
            pos = 0
            tables = defaultdict(list)
            for value, node in zip(lines, nodes, strict=True):
                matches = tree.xpath(node["xpath"])
                assert len(matches) == 1
                el = matches[0]
                tag = el.tag
                if re.fullmatch(r"h[1-6]", tag):
                    binding.add(
                        pos + int(tag[1]) + 1, pos + len(value), "section", "original agency DOM heading", int(tag[1])
                    )
                elif tag == "title":
                    binding.add(pos, pos + len(value), "title", "original HTML title")
                elif tag == "li":
                    binding.add(pos, pos + len(value), "list_item", "original agency DOM list")
                elif tag == "tr":
                    cells = [c for c in el if c.tag in ("td", "th")]
                    texts = [dom.plain(c) for c in cells]
                    assert value == "| " + " | ".join(texts) + " |"
                    par = el.xpath("ancestor::table[1]")[0]
                    key = par.getroottree().getpath(par)
                    tables[key].append(cell_row(pos + 2, texts, [c.tag == "th" for c in cells]))
                pos += len(value) + 1
            for rows in tables.values():
                binding.grid("native original agency table", rows)
        pages.append(binding.build())
    return pages


def mixed_pages(panel):
    base = MIXED / panel
    root = base / "whole-library"
    p = root / "sources.json.gz"
    assert study.filehash(p) == study.read(root / "complete.json")["source"]
    snap = frozen.load(p)
    meta = {r["document"]: r for r in study.read(base / "provenance.json")}
    manifest = study.read(base / "library.json")
    native = {r["table"]: r for r in manifest["linkedTables"]}
    records = {r["document"]: r for r in manifest["documents"]}
    with tarfile.open(DATA / "qasper.tgz") as tx:
        papers = json.load(tx.extractfile("qasper-train-v0.3.json"))
    money = {r["table"]["uid"]: r for r in study.read(DATA / "tatqa.json")}
    gov = {k: v for group in study.read(DATA / "d2-doc.json")["doc_data"].values() for k, v in group.items()}
    revised = revision_docs(panel)
    pages = []
    for doc, text in snap["texts"].items():
        bind = Binding(doc, snap["titles"][doc], text)
        origin = snap["origins"][doc]
        if "table" in origin:
            table_source(bind, native[origin["table"]])
        elif "target" in origin:
            title, sep, body = text.partition("\n")
            assert sep and title == bind.title and study.qc.digest(body.encode()) == origin["content"]
            bind.add(0, len(title), "title", "published article title")
        else:
            rec = records[doc]
            raw = (base / rec["path"]).read_bytes()
            assert study.qc.digest(raw) == rec["sha256"] and raw.decode() == text
            uid = meta[doc]["upstream"]
            typ = rec["namespace"]
            if typ == "research":
                research(bind, papers[uid])
            elif typ == "government":
                government(bind, gov[uid])
            elif typ == "finance":
                finance(bind, money[uid])
            elif typ == "nq-revision":
                original = revised[str(uid)]
                assert study.qc.digest(original["html"].encode()) == meta[doc]["htmlSHA256"]
                wiki_revision(bind, original)
            elif typ == "fiction":
                assert text.startswith(bind.title + "\n\n")
                bind.add(0, len(bind.title), "title", "published fiction title")
            else:
                raise ValueError(typ)
        pages.append(bind.build())
    return pages
