"""Issue one reversible citation for an explicitly named, completely delivered group in a verified Office table."""

import base64
import json
import re
from collections import defaultdict

from .cell_citation_lookup import unwrap
from .compact_table_citations_mcp import ALIAS, bound_target, fingerprint
from .native_source_audit import split_cells
from .native_table_citations_mcp import NativeTableCitationServer
from .section_mcp import encoded

COMPARE = re.compile(
    r"\b(all|every|highest|lowest|maximum|minimum|range|spread|smallest|largest|across|compare)\b", re.I
)
GROUP = re.compile(r"office-set1-([0-9a-f]{32})-(\d{1,4})-([a-zA-Z0-9_-]{1,180})\.([0-9a-f]{24})")
SHEET = re.compile(r'\bsheet\s+"([^"\n]+)"', re.I)
MAX_MEMBERS = 12


class NativeComparisonServer(NativeTableCitationServer):
    def __init__(self, corpus, originals, max_calls=None, *, library_id=None, group_labels=True):
        super().__init__(corpus, originals, max_calls=max_calls, library_id=library_id)
        self.group_labels = group_labels
        self.flat_tables = {}
        self.column_index = {}
        grouped = defaultdict(list)
        for target, row in self.bindings.items():
            grouped[row.document].append((row, target))
        for doc, (filename, profile) in self.profiles.items():
            if profile.get("kind") != "worksheet" or profile["selection"] != "complete":
                continue
            rows = sorted(grouped[doc], key=lambda item: item[0].physical_row)
            if not rows or len(rows) != profile["availableRows"]:
                continue
            head = rows[0][0].headers[0]
            labels = split_cells(self.owners[doc, head].document.lines[head - 1].rstrip("\r\n"))
            revision = self.file_records[filename]["sha256"]
            key = fingerprint([self.library_id, filename, revision, profile["sheet"]])[:32]
            self.flat_tables[key] = (doc, filename, profile["sheet"], labels, rows)

    def selection(self, query):
        if (
            query.count("=") != 1
            or not COMPARE.search(query)
            or re.search(r"\b(or|except|excluding|not)\b", query, re.I)
        ):
            return None
        files = {
            name for name in self.file_records if re.search(r"(?<![\w.])" + re.escape(name) + r"(?![\w.])", query, re.I)
        }
        if len(files) != 1:
            return None
        sheets = SHEET.findall(query)
        if len(sheets) > 1:
            return None
        found = []
        for key, (_, filename, sheet, labels, _) in self.flat_tables.items():
            if filename not in files or (sheets and sheet.casefold() != sheets[0].casefold()):
                continue
            for col, field in enumerate(labels):
                match = re.search(
                    r"(?<!\w)" + re.escape(field) + r'\s*=\s*(?:"([^"\n]{1,80})"|([0-9]{1,15})(?![\w/–-]|[.,]\d))',
                    query,
                    re.I,
                )
                if match:
                    found.append((key, col, match[1] or match[2]))
        return found[0] if len(found) == 1 else None

    def members(self, key, col, value):
        doc, _, _, labels, rows = self.flat_tables[key]
        if col >= len(labels):
            raise ValueError("Unknown group field")
        if (key, col) not in self.column_index:
            index = defaultdict(list)
            for row, target in rows:
                cells = split_cells(self.owners[doc, row.line].document.lines[row.line - 1].rstrip("\r\n"))
                index[cells[col]].append((row, target))
            self.column_index[key, col] = index
        return self.column_index[key, col].get(value, ())

    def group_target(self, key, col, value, members):
        token = base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")
        if len(token) > 180:
            return None
        check = fingerprint([key, col, value, [t for _, t in members]])[:24]
        return f"office-set1-{key}-{col}-{token}.{check}"

    def offer(self, query, packet):
        selection = self.selection(query)
        if not selection:
            return packet
        key, col, value = selection
        doc, filename, sheet, labels, _ = self.flat_tables[key]
        members = self.members(key, col, value)
        if not 2 <= len(members) <= MAX_MEMBERS:
            return packet
        available = packet.get("rowCitations", {}).get(doc, {})
        if any(str(row.line) not in available for row, _ in members):
            return packet
        target = self.group_target(key, col, value, members)
        if not target:
            return packet
        group = {
            "file": filename,
            "sheet": sheet,
            "field": labels[col],
            "equals": value,
            "nativeRows": [r.physical_row for r, _ in members],
            "individualCitations": [available[str(r.line)] for r, _ in members],
        }
        if self.group_labels:
            group["citation"] = self.citation_aliases.issue(target)
        return {**packet, "completeGroup": group}

    def open_group(self, target):
        match = GROUP.fullmatch(target)
        if not match or match[1] not in self.flat_tables:
            raise ValueError("Unknown original table group or file revision")
        key, col = match[1], int(match[2])
        try:
            value = base64.urlsafe_b64decode(match[3] + "=" * (-len(match[3]) % 4)).decode()
        except (UnicodeError, ValueError) as exc:
            raise ValueError("Invalid original group value") from exc
        members = self.members(key, col, value)
        if not 2 <= len(members) <= MAX_MEMBERS or self.group_target(key, col, value, members) != target:
            raise ValueError("Altered original group citation")
        opened = [self._open(t) for _, t in members]
        sources = {s["start_line"]: s for row in opened for s in row["sources"]}
        doc, filename, sheet, labels, _ = self.flat_tables[key]
        native = {
            "file": filename,
            "sheet": sheet,
            "sha256": self.file_records[filename]["sha256"],
            "field": labels[col],
            "equals": value,
            "fieldHeader": opened[0]["native"]["headerCells"][col],
            "headerCells": opened[0]["native"]["headerCells"],
            "members": [
                {"physicalRow": r["native"]["physicalRow"], "dataCells": r["native"]["dataCells"]} for r in opened
            ],
        }
        return {
            "kind": "native_complete_table_group",
            "citation": target,
            "document": doc,
            "native": native,
            "sources": [sources[n] for n in sorted(sources)],
        }

    def call(self, name, args):
        if name == "open_row_citation" and isinstance(args, dict) and isinstance(args.get("citation"), str):
            target = unwrap(args["citation"].strip())
            if ALIAS.fullmatch(target):
                target = bound_target(target, args.get("binding"))
            if target.startswith("office-set1-"):
                if self.remaining == 0:
                    raise ValueError("Retrieval allowance reached")
                if set(args) != (
                    {"citation", "binding"} if ALIAS.fullmatch(unwrap(args["citation"].strip())) else {"citation"}
                ):
                    raise ValueError("Unexpected original group arguments")
                result = self.open_group(target)
                if self.remaining is not None:
                    self.remaining -= 1
                return result
        packet = super().call(name, args)
        return self.offer(args["query"], packet) if name == "search_passages" else packet

    def handle(self, message):
        reply = super().handle(message)
        if (
            reply
            and (result := reply.get("result", {}))
            and (g := result.get("structuredContent", {}).get("completeGroup"))
        ):
            display = json.loads(result["content"][0]["text"])
            display["completeGroup"] = group_text(g)
            result["content"] = [{"type": "text", "text": encoded(display)}]
        return reply


def group_text(g):
    aliases = ", ".join("[" + r + "]" for r in g["individualCitations"])
    note = (
        f"Complete original set in {g['file']}, sheet {g['sheet']}, {g['field']} = {json.dumps(g['equals'])}. "
        f"All {len(g['nativeRows'])} matching rows are shown: {aliases}."
    )
    if "citation" in g:
        note += f" [{g['citation']}] cites that complete set with its column headers."
    return note
