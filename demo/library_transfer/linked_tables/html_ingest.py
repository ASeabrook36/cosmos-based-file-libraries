"""Index source-authored local HTML links, table cells and logical prose blocks.

Install once with HTMLLibrary(directory). Each edge has a source_id and,
for native table origins, a row_id and cell_id. Resolved target_ids identify
logical blocks at the linked file or fragment. A file-wide link alone makes
no claim about which of that file's blocks supplies the requested fact.
open() and open_link() verify original bytes against installed revisions.
Unresolved links carry a reason and never produce guessed targets.
"""

import bisect
import codecs
import hashlib
import html
import json
import re
import unicodedata
from array import array
from collections import defaultdict
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

VOID = set("area base br col embed hr img input link meta param source track wbr".split())
HIDDEN = {"head", "script", "style", "template", "noscript"}
HEADINGS = {f"h{i}" for i in range(1, 7)}
PROSE = {"p", "li", "dt", "dd", "blockquote", "figcaption", "pre", "address"}
BLOCKS = (
    HEADINGS
    | PROSE
    | {
        "article",
        "section",
        "div",
        "main",
        "header",
        "footer",
        "table",
        "tr",
        "th",
        "td",
        "tbody",
        "thead",
        "tfoot",
        "ol",
        "ul",
        "dl",
        "br",
        "hr",
    }
)
GROUPS = {"thead", "tbody", "tfoot"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ident(*fields):
    return digest(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode())[:32]


class StaleSourceError(ValueError):
    """The installed raw source no longer matches this handle."""


@dataclass(eq=False)
class Element:
    tag: str
    attrs: list
    start: int
    open_end: int
    parent: object
    end: int = 0
    children: list = field(default_factory=list)

    def values(self, key):
        return [v or "" for k, v in self.attrs if k == key]

    def attr(self, key):
        values = self.values(key)
        return values[0] if len(values) == 1 else ""

    def ancestor(self, tags):
        node = self.parent
        while node is not None:
            if node.tag in tags:
                return node
            node = node.parent
        return None

    def under(self, ancestor):
        node = self
        while node is not None:
            if node is ancestor:
                return True
            node = node.parent
        return False


class OriginalParser(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.starts = [0, *[m.end() for m in re.finditer("\n", text)]]
        self.stack = [Element("root", [], 0, 0, None, len(text))]
        self.nodes = []
        self.text_nodes = []
        self.feed(text)
        self.close()
        self.pop_from(1, len(text))

    def source_offset(self):
        line, col = self.getpos()
        return self.starts[line - 1] + col

    def pop_from(self, i, end):
        while len(self.stack) > i:
            self.stack.pop().end = end

    def implicit(self, tags, stops, at):
        for i in range(len(self.stack) - 1, 0, -1):
            tag = self.stack[i].tag
            if tag in tags:
                self.pop_from(i, at)
                return
            if tag in stops:
                return

    def start(self, tag, attrs, closed):
        at = self.source_offset()
        upper = at + len(self.get_starttag_text())
        if tag in BLOCKS - {"br"}:
            self.implicit({"p"}, {"td", "th", "li", "body", "table"}, at)
        if tag in {"td", "th"}:
            self.implicit({"td", "th"}, {"tr", "table"}, at)
        elif tag == "tr":
            self.implicit({"tr"}, {"table"}, at)
        elif tag in GROUPS:
            self.implicit(GROUPS, {"table"}, at)
        elif tag == "li":
            self.implicit({"li"}, {"ul", "ol"}, at)
        elif tag in {"dt", "dd"}:
            self.implicit({"dt", "dd"}, {"dl"}, at)
        elif tag in HEADINGS:
            self.implicit(HEADINGS, {"body", "section", "article"}, at)
        el = Element(tag, attrs, at, upper, self.stack[-1], upper)
        self.nodes.append(el)
        self.stack[-1].children.append(el)
        if not closed and tag not in VOID:
            self.stack.append(el)

    def handle_starttag(self, tag, attrs):
        self.start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self.start(tag, attrs, True)

    def handle_endtag(self, tag):
        at = self.source_offset()
        end = self.text.find(">", at) + 1 or len(self.text)
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                self.pop_from(i + 1, at)
                self.pop_from(i, end)
                return

    def body_text(self, data, end):
        if data:
            self.stack[-1].children.append(data)
            self.text_nodes.append((self.stack[-1], self.source_offset(), end, data))

    def handle_data(self, data):
        self.body_text(data, self.source_offset() + len(data))

    def handle_entityref(self, name):
        at = self.source_offset()
        end = at + len(name) + 1
        end += self.text[end : end + 1] == ";"
        self.body_text(html.unescape(self.text[at:end]), end)

    def handle_charref(self, name):
        at = self.source_offset()
        end = at + len(name) + 2
        end += self.text[end : end + 1] == ";"
        self.body_text(html.unescape(self.text[at:end]), end)


def hidden(node):
    while node is not None:
        if node.tag in HIDDEN or node.tag == "title" or node.values("hidden"):
            return True
        node = node.parent
    return False


def visible(node, *, skip_tables=False):
    pieces = []

    def visit(n):
        if n.tag in HIDDEN or n.values("hidden") or (skip_tables and n is not node and n.tag == "table"):
            return
        boundary = n.tag in BLOCKS
        if boundary:
            pieces.append(" ")
        for child in n.children:
            if isinstance(child, str):
                pieces.append(child)
            else:
                visit(child)
        if boundary:
            pieces.append(" ")

    visit(node)
    return " ".join("".join(pieces).split())


def decode(data):
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8"), "utf-8", 3
    if data.startswith(codecs.BOM_UTF16_LE):
        return data[2:].decode("utf-16-le"), "utf-16-le", 2
    if data.startswith(codecs.BOM_UTF16_BE):
        return data[2:].decode("utf-16-be"), "utf-16-be", 2
    header = re.search(rb"<meta\b[^>]*\bcharset\s*=\s*[\x22\x27]?\s*([a-zA-Z0-9_-]+)", data[:2048], re.I)
    label = header[1].decode("ascii").lower() if header else "utf-8"
    encoding = {
        "utf-8": "utf-8",
        "utf8": "utf-8",
        "us-ascii": "ascii",
        "windows-1252": "cp1252",
        "cp1252": "cp1252",
        "iso-8859-1": "cp1252",
        "latin1": "cp1252",
    }.get(label)
    if encoding is None:
        raise ValueError("Unsupported HTML character encoding: " + label)
    return data.decode(encoding), encoding, 0


@dataclass(frozen=True)
class Unit:
    id: str
    document: str
    kind: str
    text: str
    start_byte: int
    end_byte: int
    start_line: int
    end_line: int
    revision: str
    headers: tuple = ()
    cells: tuple = ()
    header_status: str = "none"
    caption_id: str | None = None


@dataclass(frozen=True)
class Edge:
    id: str
    source_id: str
    row_id: str | None
    cell_id: str | None
    href: str
    status: str
    reason: str
    target_document: str | None
    target_ids: tuple
    start_byte: int
    end_byte: int
    target_kind: str | None
    target_start_byte: int | None
    target_end_byte: int | None


class Document:
    def __init__(self, name, data):
        self.name = name
        self.revision = digest(data)
        self.raw, self.encoding, bom = decode(data)
        p = OriginalParser(self.raw)
        self.nodes = p.nodes
        self.text_nodes = p.text_nodes
        self.starts = [0, *[m.end() for m in re.finditer(r"\r\n|\r|\n", self.raw)]]
        self.bytes = array("Q", [bom])
        pos = bom
        for ch in self.raw:
            pos += len(ch.encode(self.encoding))
            self.bytes.append(pos)
        assert pos == len(data)
        title = next((n for n in self.nodes if n.tag == "title"), None)
        self.title = visible(title) if title else name
        self.ids = defaultdict(list)
        self.names = defaultdict(list)
        self.prose_nodes = {}
        self.target_blocks = {}
        self.base = []
        for n in self.nodes:
            for i in n.values("id"):
                if i:
                    self.ids[i].append(n)
            if n.tag == "a":
                for i in n.values("name"):
                    if i:
                        self.names[i].append(n)
            if n.tag == "base" and n.values("href"):
                self.base.append(n)

    def unit(self, n, kind, text, **details):
        a, b = self.bytes[n.start], self.bytes[n.end]
        return Unit(
            ident(self.name, self.revision, kind, a, b),
            self.name,
            kind,
            text,
            a,
            b,
            bisect.bisect_right(self.starts, n.start),
            bisect.bisect_right(self.starts, max(n.start, n.end - 1)),
            self.revision,
            **details,
        )


def span_count(cell, attr):
    value = cell.attr(attr).strip()
    if not value:
        return 1
    if not re.fullmatch(r"[0-9]{1,4}", value):
        return None
    return int(value) if 1 <= int(value) <= 1000 else None


class HTMLLibrary:
    def __init__(self, root, *, files=None):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Expected an HTML library directory")
        self.documents = {}
        self.units = {}
        self.rows = []
        self.prose = []
        self.links = []
        self.skipped = {}
        self._edges = {}
        self._pending = []
        self._paths = defaultdict(list)
        for p in sorted(self.root.rglob("*")):
            if p.suffix.lower() not in {".html", ".htm"} or not p.is_file():
                continue
            name = p.relative_to(self.root).as_posix()
            if files is not None and name not in files:
                continue
            if self._safe(name) is None:
                self.skipped[name] = "symlink_or_nonlocal"
                continue
            try:
                doc = Document(name, p.read_bytes())
            except (UnicodeError, ValueError) as exc:
                self.skipped[name] = str(exc)
                continue
            self.documents[name] = doc
            self._paths[unicodedata.normalize("NFC", name)].append(name)
        for doc in self.documents.values():
            self._ingest(doc)
        for doc, origin, row, cell, node in self._pending:
            edge = self._resolve(doc, origin, row, cell, node)
            self.links.append(edge)
            self._edges[edge.id] = edge

    def _safe(self, name):
        p = self.root / name
        if not p.is_relative_to(self.root) or ".." in Path(name).parts:
            return None
        if any(x.is_symlink() for x in (p, *p.parents) if x.is_relative_to(self.root)):
            return None
        return p

    def _record(self, unit):
        self.units[unit.id] = unit
        return unit

    def _ingest(self, d):
        eligible = []
        for n in d.nodes:
            if hidden(n) or n.ancestor({"table"}):
                continue
            if n.tag in PROSE | HEADINGS:
                eligible.append(n)
        # Inner authored paragraphs avoid indexing a list or quote and its identical children twice.
        allowed = set(eligible)
        containers = {p for n in eligible for p in self._parents(n) if p in allowed}
        for n in eligible:
            if n in containers:
                continue
            text = visible(n, skip_tables=True)
            if text:
                unit = self._record(d.unit(n, "heading" if n.tag in HEADINGS else "prose", text))
                d.prose_nodes[n] = unit
                self.prose.append(unit)
        # Bare text before, after or between native blocks must also survive.
        blocks = []
        active = None
        for parent, start, end, text in d.text_nodes:
            ancestry = (parent, *self._parents(parent))
            if hidden(parent) or any(n.tag == "table" or n in d.prose_nodes for n in ancestry):
                active = None
                continue
            host = next((n for n in ancestry if n.tag in BLOCKS or n.tag in {"body", "root"}), ancestry[-1])
            if active is None or active.parent is not host:
                active = Element("textblock", [], start, start, host, end)
                blocks.append(active)
            active.children.append(text)
            active.end = end
        for n in blocks:
            text = visible(n)
            if text:
                u = self._record(d.unit(n, "prose", text))
                d.prose_nodes[n] = u
                self.prose.append(u)
        by_table = defaultdict(list)
        by_row = defaultdict(list)
        by_cell = defaultdict(list)
        for n in d.nodes:
            if hidden(n):
                continue
            if n.tag == "tr" and (table := n.ancestor({"table"})):
                by_table[table].append(n)
            if (
                n.tag in {"th", "td"}
                and (row := n.ancestor({"tr"}))
                and n.ancestor({"table"}) is row.ancestor({"table"})
            ):
                by_row[row].append(n)
            if n.tag == "a" and n.values("href"):
                if cell := n.ancestor({"td", "th"}):
                    by_cell[cell].append(n)
                elif not n.ancestor({"table"}):
                    owner = next((p for p in self._parents(n) if p in d.prose_nodes), None)
                    if owner is None:
                        owner = next(
                            (
                                p
                                for p in d.prose_nodes
                                if p.tag == "textblock" and p.start < n.end and p.end > n.open_end
                            ),
                            None,
                        )
                    # A visible link containing only an image can still have a verified source anchor.
                    origin = d.prose_nodes[owner] if owner else self._record(d.unit(n, "link", visible(n)))
                    self._pending.append((d, origin, None, None, n))
        for table, rows in by_table.items():
            captions = [n for n in table.children if isinstance(n, Element) and n.tag == "caption" and not hidden(n)]
            caption = self._record(d.unit(captions[0], "caption", visible(captions[0]))) if len(captions) == 1 else None
            self._table(d, rows, by_row, by_cell, caption.id if caption else None)

    @staticmethod
    def _parents(node):
        p = node.parent
        while p is not None:
            yield p
            p = p.parent

    def _table(self, d, rows, by_row, links, caption_id):
        occupied = {}
        physical = {}
        groups = {}
        row_at = {}
        row_end = {}
        all_cells = []
        previous_group = None
        for i, row in enumerate(rows):
            group = row.ancestor(GROUPS)
            col = 0
            if group is not previous_group:
                occupied = {}
            previous_group = group
            for cell in by_row[row]:
                colw = span_count(cell, "colspan")
                height = span_count(cell, "rowspan")
                if cell.attr("rowspan").strip() == "0":
                    # The native value zero extends to the end of the current row group.
                    height = (
                        next((j for j in range(i + 1, len(rows)) if rows[j].ancestor(GROUPS) is not group), len(rows))
                        - i
                    )
                while occupied.get(col, -1) >= i:
                    col += 1
                groups[cell] = group
                row_at[cell] = i
                all_cells.append(cell)
                row_end[cell] = i + (height or 1)
                if colw is None or height is None:
                    physical[cell] = None
                    continue
                columns = range(col, col + colw)
                if any(occupied.get(c, -1) >= i for c in columns):
                    physical[cell] = None
                else:
                    physical[cell] = (col, col + colw)
                    for c in columns:
                        occupied[c] = i + height - 1
                col += colw
        # Ambiguous geometry may not justify any inferred column associations in this table.
        geometry_ok = all(physical[c] is not None for c in all_cells)
        headers = [c for c in all_cells if c.tag == "th"]
        header_units = {c: self._record(d.unit(c, "headerCell", visible(c, skip_tables=True))) for c in headers}
        for row in rows:
            cells = by_row[row]
            if not cells:
                continue
            units = []
            row_headers = []
            states = set()
            for c in cells:
                if c.tag == "th":
                    units.append(header_units[c])
                    continue
                chosen = []
                if c.values("headers"):
                    refs = c.attr("headers").split()
                    state = "explicit"
                    for ref in refs:
                        hit = d.ids.get(ref, [])
                        if len(hit) != 1 or hit[0] not in header_units:
                            state = "ambiguous" if len(hit) > 1 else "unavailable"
                            chosen = []
                            break
                        chosen.append(hit[0])
                    if not refs:
                        state = "unavailable"
                elif geometry_ok:
                    state = "native"
                    for h in headers:
                        scope = h.attr("scope").lower()
                        before = row_at[h] < row_at[c]
                        in_group = groups[h] is not None and groups[h] is groups[c]
                        overlap = max(physical[h][0], physical[c][0]) < min(physical[h][1], physical[c][1])
                        header_band = groups[h] is not None and groups[h].tag == "thead"
                        all_th = all(x.tag == "th" for x in by_row[rows[row_at[h]]])
                        if (
                            (
                                (scope == "row" or (not scope and not all_th))
                                and row_at[h] <= row_at[c] < row_end[h]
                                and physical[h][1] <= physical[c][0]
                                and groups[h] is groups[c]
                            )
                            or (scope == "rowgroup" and in_group)
                            or (
                                before
                                and overlap
                                and (scope in {"col", "colgroup"} or (not scope and (header_band or all_th)))
                            )
                        ):
                            chosen.append(h)
                    if not chosen:
                        state = "none"
                else:
                    state = "unavailable"
                refs = tuple(dict.fromkeys(header_units[h].id for h in chosen))
                units.append(
                    self._record(d.unit(c, "cell", visible(c, skip_tables=True), headers=refs, header_status=state))
                )
                row_headers.extend(refs)
                states.add(state)
            is_header = all(c.tag == "th" for c in cells)
            header_status = next(
                (s for s in ("ambiguous", "unavailable", "explicit", "native", "none") if s in states), "none"
            )
            item = self._record(
                d.unit(
                    row,
                    "headerRow" if is_header else "row",
                    " | ".join(u.text for u in units),
                    headers=tuple(dict.fromkeys(row_headers)),
                    cells=tuple(u.id for u in units),
                    header_status=header_status,
                    caption_id=caption_id,
                )
            )
            self.rows.append(item)
            for cell, u in zip(cells, units, strict=True):
                for link in links[cell]:
                    self._pending.append((d, item, item, u, link))

    @staticmethod
    def _join(relative, base):
        if any(ord(c) < 32 for c in relative) or "\\" in relative:
            return None, "unsafe_path"
        if relative.startswith("/"):
            return None, "absolute_path"
        items = base.split("/")[:-1]
        for seg in relative.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                if not items:
                    return None, "outside_library"
                items.pop()
            else:
                items.append(seg)
        path = "/".join(items)
        directory = relative.endswith("/") or relative.split("/")[-1] in {".", ".."}
        return path + ("/" if directory and path else ""), ""

    @staticmethod
    def _url(value, base):
        try:
            parsed = urlsplit(value.strip())
            if parsed.scheme or parsed.netloc:
                return None, None, "external"
            if parsed.query:
                return None, None, "query_dependent"
            if re.search(r"%(?![A-Fa-f0-9]{2})", value):
                return None, None, "invalid_percent_encoding"
            path = unquote(parsed.path, errors="strict")
            frag = unquote(parsed.fragment, errors="strict")
        except (UnicodeError, ValueError):
            return None, None, "invalid_url"
        if path:
            path, reason = HTMLLibrary._join(path, base)
            if reason:
                return None, None, reason
        else:
            path = base
        return path, frag, ""

    def _target(self, doc, href):
        base = doc.name
        if doc.base:
            values = doc.base[0].values("href")
            if len(values) != 1:
                return None, None, "ambiguous_base"
            base, _, reason = self._url(values[0], base)
            if reason:
                return None, None, "external_base" if reason == "external" else "unsupported_base"
        name, frag, reason = self._url(href, base)
        if reason:
            return None, None, reason
        if not name or name.endswith("/"):
            names = [
                f
                for ext in ("index.html", "index.htm")
                for f in self._paths.get(unicodedata.normalize("NFC", name + ext), [])
            ]
        else:
            names = self._paths.get(unicodedata.normalize("NFC", name), [])
        if len(names) != 1:
            return None, None, "ambiguous_path" if names else "missing_file"
        target = self.documents[names[0]]
        if not frag:
            return target, None, ""
        matches = target.ids.get(frag, []) or target.names.get(frag, [])
        if len(matches) != 1:
            return target, None, "ambiguous_fragment" if matches else "missing_fragment"
        return target, matches[0], ""

    def _prose_targets(self, doc, fragment):
        nodes = sorted(doc.prose_nodes, key=lambda n: n.start)
        if fragment is None:
            return tuple(doc.prose_nodes[n].id for n in nodes)
        if hidden(fragment):
            return ()
        focus = fragment
        if fragment.tag == "a" and not visible(fragment):
            after = next((n for n in nodes if n.start >= fragment.end), None)
            if after and not doc.raw[fragment.end : after.start].strip():
                focus = after
        if focus.tag in HEADINGS or focus.ancestor(HEADINGS):
            head = focus if focus.tag in HEADINGS else focus.ancestor(HEADINGS)
            parent = head.ancestor({"section", "article", "main", "body"})
            upper = parent.end if parent else len(doc.raw)
            stop = next(
                (
                    n.start
                    for n in nodes
                    if n.start > head.start
                    and n.start < upper
                    and n.tag in HEADINGS
                    and int(n.tag[1]) <= int(head.tag[1])
                ),
                upper,
            )
            values = [n for n in nodes if head.start <= n.start < stop]
        else:
            values = [n for n in nodes if n.under(focus)]
            if not values:
                ancestor = next((n for n in self._parents(focus) if n in doc.prose_nodes), None)
                if ancestor:
                    values = [ancestor]
                else:
                    values = [n for n in nodes if n.tag == "textblock" and n.start < focus.end and n.end > focus.start]
        return tuple(doc.prose_nodes[n].id for n in values)

    def _resolve(self, d, origin, row, cell, anchor):
        hrefs = anchor.values("href")
        href = hrefs[0] if hrefs else ""
        if len(hrefs) != 1:
            target, focus, reason = None, None, "ambiguous_href"
        else:
            target, focus, reason = self._target(d, href)
        target_ids = ()
        if target and not reason:
            if focus not in target.target_blocks:
                target.target_blocks[focus] = self._prose_targets(target, focus)
            target_ids = target.target_blocks[focus]
            if not target_ids:
                reason = "no_target_prose"
        status = "resolved" if not reason else ("ambiguous" if reason.startswith("ambiguous") else "unavailable")
        edge_id = ident(
            d.name, d.revision, anchor.start, anchor.end, href, target.revision if target else "", target_ids
        )
        located = target is not None and reason not in {"ambiguous_fragment", "missing_fragment"}
        return Edge(
            edge_id,
            origin.id,
            row.id if row else None,
            cell.id if cell else None,
            href,
            status,
            reason,
            target.name if target else None,
            target_ids,
            d.bytes[anchor.start],
            d.bytes[anchor.end],
            ("fragment" if focus else "document") if located else None,
            (target.bytes[focus.start] if focus else 0) if located else None,
            (target.bytes[focus.end] if focus else target.bytes[-1]) if located else None,
        )

    def _current(self, doc):
        p = self._safe(doc.name)
        if p is None or not p.is_file():
            raise StaleSourceError("Source is no longer a verified local file")
        data = p.read_bytes()
        if digest(data) != doc.revision:
            raise StaleSourceError("Original HTML revision changed: " + doc.name)
        return data

    def _render(self, unit_id, data):
        unit = self.units[unit_id]
        doc = self.documents[unit.document]
        return {
            "id": unit.id,
            "document": unit.document,
            "kind": unit.kind,
            "text": unit.text,
            "revision": unit.revision,
            "raw_html": data[unit.start_byte : unit.end_byte].decode(doc.encoding),
            "start_byte": unit.start_byte,
            "end_byte": unit.end_byte,
            "start_line": unit.start_line,
            "end_line": unit.end_line,
            "headers": unit.headers,
            "cells": unit.cells,
            "header_status": unit.header_status,
            "caption_id": unit.caption_id,
        }

    def open(self, unit_id):
        unit = self.units[unit_id]
        return self._render(unit_id, self._current(self.documents[unit.document]))

    def open_link(self, edge_id, target_id=None):
        """Reopen the original link and either its native candidates or one verified member."""
        edge = self._edges[edge_id]
        if target_id is not None and target_id not in edge.target_ids:
            raise ValueError("The selected source block is outside this link's verified destination")
        origin = self.units[edge.source_id]
        doc = self.documents[origin.document]
        source = self._current(doc)
        data = {doc.name: source}
        if edge.target_document and edge.target_document not in data:
            data[edge.target_document] = self._current(self.documents[edge.target_document])

        def opened(k):
            return self._render(k, data[self.units[k].document])

        target = self.documents.get(edge.target_document)
        return {
            "id": edge.id,
            "status": edge.status,
            "reason": edge.reason,
            "href": edge.href,
            "source": opened(edge.source_id),
            "anchor_html": source[edge.start_byte : edge.end_byte].decode(doc.encoding),
            "anchor_start_byte": edge.start_byte,
            "anchor_end_byte": edge.end_byte,
            "row": opened(edge.row_id) if edge.row_id else None,
            "cell": opened(edge.cell_id) if edge.cell_id else None,
            "headers": [opened(k) for k in origin.headers],
            "cell_headers": [opened(k) for k in self.units[edge.cell_id].headers] if edge.cell_id else [],
            "caption": opened(origin.caption_id) if origin.caption_id else None,
            "targets": [opened(k) for k in ((target_id,) if target_id is not None else edge.target_ids)],
            "destination": {
                "document": edge.target_document,
                "kind": edge.target_kind,
                "revision": target.revision,
                "start_byte": edge.target_start_byte,
                "end_byte": edge.target_end_byte,
            }
            if edge.target_kind
            else None,
        }
