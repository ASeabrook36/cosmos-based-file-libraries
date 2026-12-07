"""Open an ordinary projected line reference with its verified original worksheet or Word table headers."""

from .table_line_open import TableLineOpener


class NativeTableLineOpener:
    """Use with a trusted, authorized NativeTableCitationServer for the selected source library."""

    def __init__(self, server):
        self.server = server
        self.lines = TableLineOpener(server.corpus, server.library_id)

    def bind(self, answer, delivered):
        visible = self.lines.context.visible(delivered)
        links = []
        for ref in self.lines.references.finditer(answer):
            doc = ref["doc"]
            first, last = int(ref["first"]), int(ref["last"] or ref["first"])
            if not 1 <= last - first + 1 <= 40:
                continue
            ids = [self.server.row_index.get((doc, n)) for n in range(first, last + 1)]
            if not all(ids) or any((doc, n) not in visible for n in range(first, last + 1)):
                continue
            rows = [self.server.bindings[i] for i in ids]
            headers = rows[0].headers
            if any(r.section != rows[0].section or r.headers != headers for r in rows):
                continue
            if any((doc, n) not in visible for n in headers):
                continue
            links.append({"start": ref.start(), "end": ref.end(), "reference": ref[0], "targets": ids})
        return {"answer": answer, "links": links}

    def open(self, link):
        # Durable targets are revision- and library-scoped by the original Office reader.
        return [self.server.call("open_row_citation", {"citation": target}) for target in link["targets"]]
