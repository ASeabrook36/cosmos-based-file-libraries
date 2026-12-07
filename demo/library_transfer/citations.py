"""Resolve explicitly declared Markdown column headers and a data row as one source citation."""

import hashlib
import json
import re

from demo.library_transfer.reader.engine import tokens

DIVIDER_CELL = re.compile(r"\s*:?-{3,}:?\s*\Z")


def cells(line):
    # Quoted pipes and inline-code pipes cannot be parsed safely by this small adapter.
    if "\\|" in line or "`" in line or "|" not in line:
        return []
    result = line.strip().strip("|").split("|")
    return result if len(result) >= 2 else []


class TableCitations:
    def __init__(self, engine):
        self.engine = engine
        self.by_row = {}
        self.targets = {}
        for doc, lines in engine.lines.items():
            head = None
            cols = 0
            for line_no, line in enumerate(lines, 1):
                fields = cells(line)
                if fields and all(DIVIDER_CELL.fullmatch(c) for c in fields):
                    before = cells(lines[line_no - 2]) if line_no > 1 else []
                    if len(before) == len(fields) and any(x.strip() for x in before):
                        head = line_no - 1
                        cols = len(fields)
                    else:
                        head = None
                elif head is not None and len(fields) == cols and any(x.strip() for x in fields):
                    self.add_grid(doc, (head,), (line_no,))
                else:
                    head = None

    def add_grid(self, doc, headers, rows):
        headers = tuple(headers)
        revision = self.engine.digests[doc]
        size = len(self.engine.lines[doc])
        if not headers or tuple(sorted(set(headers))) != headers or headers[0] < 1 or headers[-1] >= size:
            raise ValueError("Invalid original table header lines")
        for row in rows:
            if not headers[-1] < row <= size:
                raise ValueError("Invalid original table row")
            # Retain the established identifier for a single declared header.
            address = [doc, revision, headers[0] if len(headers) == 1 else headers, row]
            data = json.dumps(address, ensure_ascii=False, separators=(",", ":")).encode()
            handle = "table-" + hashlib.sha256(data).hexdigest()[:32]
            self.by_row[doc, row] = handle
            self.targets[handle] = (doc, revision, headers, row)

    def available(self, sources):
        handles = {}
        for s in sources:
            doc = s["document"]
            for n in range(s["start_line"], s["end_line"] + 1):
                h = self.by_row.get((doc, n))
                if h is not None:
                    _, _, headers, row = self.targets[h]
                    handles[h] = {"citation": h, "document": doc, "headerLine": headers[0], "rowLine": row}
                    if len(headers) > 1:
                        handles[h]["headerLines"] = list(headers)
        return list(handles.values())

    def open(self, handle):
        if handle not in self.targets:
            raise ValueError("Unknown table citation")
        doc, revision, headers, row = self.targets[handle]
        parts = []
        sources = []
        for n in (*headers, row):
            text = self.engine.lines[doc][n - 1]
            label = f"{doc}:L{n}-L{n}"
            parts.append(f"[{label}]\n{text}")
            sources.append(
                dict(
                    document=doc,
                    start_line=n,
                    end_line=n,
                    start_char=0,
                    end_char=len(text),
                    source_sha256=revision,
                    citation=label,
                    text=text,
                )
            )
        view = "\n\n".join(parts)
        return {"text": view, "tokens": tokens(view), "sources": sources}
