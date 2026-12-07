"""Resolve a caller's explicit worksheet or source filename to an unambiguous active exact-lookup table."""

from collections import defaultdict

from .section_mcp import Server


class NamedTableScopes(Server):
    def __init__(self, backend):
        super().__init__(backend.library)
        self.backend = backend
        self.tools = dict(backend.tools)
        self.aliases = defaultdict(set)
        if "lookup_rows" not in self.tools:
            return
        sheets = backend.native_rows.sheets if backend.native_rows else {}
        for ref, header in backend.keys.by_ref.items():
            document = header.section.document.name
            names = {document}
            if sheet := sheets.get(document):
                filename, tab = sheet.profile["file"], sheet.profile["sheet"]
                names.update((filename, tab, filename + "#" + tab))
            for name in names:
                self.aliases[name.casefold()].add(ref)
        help_text = (
            "Optional. Omit to search all matching tables. Use fiscal_year for edition scope. "
            "To restrict a table, copy its returned table reference or supply the exact workbook, snapshot "
            "filename or worksheet name when it identifies one table."
        )
        desc, fields, required = self.tools["lookup_rows"]
        self.tools["lookup_rows"] = desc, {**fields, "table": {**fields["table"], "description": help_text}}, required

    def call(self, name, args):
        if name == "lookup_rows" and isinstance(args, dict) and "table" in args and self.aliases:
            requested = args["table"]
            if isinstance(requested, str) and requested not in self.backend.keys.by_ref:
                candidates = self.aliases.get(requested.strip().casefold(), ())
                if len(candidates) != 1:
                    reason = "Ambiguous table name." if candidates else "Unknown or stale table name."
                    raise ValueError(
                        reason + " Use an exact workbook/snapshot filename or copy a returned table reference. "
                        "To search every matching table for a fiscal year, supply fiscal_year and omit table."
                    )
                args = {**args, "table": next(iter(candidates))}
        return self.backend.call(name, args)
