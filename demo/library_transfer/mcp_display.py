"""A host-side rendering of an MCP result. Keep revision-bound permanent identifiers outside the model context."""

import json


class AgentView:
    """One agent conversation in one authorized library. Persist the original result alongside its final citations."""

    def __init__(self):
        self.citations = {}
        self.by_citation = {}
        self.revisions = {}
        self.by_revision = {}

    @staticmethod
    def _remember(value, prefix, forward, reverse):
        if value not in forward:
            key = prefix + str(len(forward) + 1)
            forward[value] = key
            reverse[key] = value
        return forward[value]

    def render(self, payload):
        if "evidence" not in payload:
            return payload
        docs = {}
        for row in payload["documents"]:
            name = row["document"]
            revision = self._remember((name, row["revision"]), "v", self.by_revision, self.revisions)
            docs[name] = {"file": name, "revision": revision}
        for row in payload.get("tableCitations", []):
            alias = self._remember(row["citation"], "t", self.by_citation, self.citations)
            header = row.get("headerLines", [row["headerLine"]])
            addresses = docs[row["document"]].setdefault("tables", {})
            key = ",".join(map(str, header))
            addresses.setdefault(key, {})[str(row["rowLine"])] = alias
        return {
            "evidence": payload["evidence"],
            "documents": list(docs.values()),
            **{k: v for k, v in payload.items() if k not in ("evidence", "documents", "tableCitations")},
        }

    def arguments(self, tool, args):
        args = dict(args)
        if tool == "open_table_citation" and args.get("citation") in self.citations:
            args["citation"] = self.citations[args["citation"]]
        if tool in ("list_sections", "read_section") and args.get("revision") in self.revisions:
            file, revision = self.revisions[args["revision"]]
            if args.get("document") != file:
                raise ValueError("Revision handle belongs to a different file")
            args["revision"] = revision
        return args

    def expand(self, view):
        """Recover canonical tool data for persisted citations or an independent round-trip check."""
        if "evidence" not in view:
            return view
        documents = []
        rows = []
        for item in view["documents"]:
            name = item["file"]
            file, revision = self.revisions[item["revision"]]
            if file != name:
                raise ValueError("Mismatched file and revision")
            documents.append({"document": name, "revision": revision})
            for key, members in item.get("tables", {}).items():
                heads = [int(h) for h in key.split(",")]
                for row, alias in members.items():
                    binding = {
                        "citation": self.citations[alias],
                        "document": name,
                        "headerLine": heads[0],
                        "rowLine": int(row),
                    }
                    if len(heads) > 1:
                        binding["headerLines"] = heads
                    rows.append(binding)
        result = {**view, "documents": documents}
        if rows:
            result["tableCitations"] = rows
        return result


GUIDE = (
    "Use file names and revision handles for section tools. In tables, the outer key gives original header "
    "line numbers and each row maps its original line number to the citation accepted by open_table_citation."
)


def normalize(payload):
    """Citation offer order is immaterial. The evidence text and position of every source character must agree."""
    result = dict(payload)
    if result.get("tableCitations"):
        result["tableCitations"] = sorted(result["tableCitations"], key=lambda r: json.dumps(r, sort_keys=True))
    return result
