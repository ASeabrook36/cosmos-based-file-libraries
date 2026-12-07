"""Show short table citations to an agent and save revision-pinned targets with its answer."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from .cell_citation_lookup import LINE_REF, PAIRS, SEPARATORS, unwrap
from .row_header_citations_mcp import ROW_HELP, RowHeaderServer, annotated_sources
from .section_mcp import encoded, serve

ALIAS = re.compile(r"R[1-9][0-9]{0,11}")
GROUP = re.compile(r"[\[(【（［][^\[\]()【】（）［］\n]{1,800}[\])】）］]")
PARTS = re.compile(r"\s*(?:[" + SEPARATORS + r"]|\band\b)\s*")
TARGET = re.compile(r"table1-([0-9a-f]{64})-([1-9][0-9]{0,11})-([0-9a-f]{24})")
COMPACT_HELP = (
    "Cite a table row with its bracketed label, such as [R1]. Each label opens that row with its column headers."
)
ALIAS_ARG = {"type": "string", "description": "A durable citation, or an alias with its saved answer binding."}


def fingerprint(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def groups(text):
    """Interpret aliases only in citation groups, never a literal R1 embedded in ordinary prose."""
    for group in GROUP.finditer(text):
        value = group[0]
        if PAIRS[value[0]] != value[-1]:
            continue
        parts = PARTS.split(value[1:-1].strip())
        if all(ALIAS.fullmatch(p) or LINE_REF.fullmatch(p) for p in parts):
            yield group


def render_binding(answer, citations):
    mentioned = {}

    def replace_alias(match):
        alias = match[0]
        if alias in citations:
            mentioned[alias] = citations[alias]
            return citations[alias]
        mentioned[alias] = None
        return alias

    chunks = []
    end = 0
    for group in groups(answer):
        chunks.append(answer[end : group.start()])
        chunks.append(re.sub(r"(?<![\w.-])R[1-9][0-9]{0,11}(?![\w.-])", replace_alias, group[0]))
        end = group.end()
    chunks.append(answer[end:])
    body = {
        "kind": "bound_table_answer",
        "answer": answer,
        "canonicalAnswer": "".join(chunks),
        "citations": {a: t for a, t in mentioned.items() if t is not None},
        "unresolved": [a for a, t in mentioned.items() if t is None],
    }
    return {**body, "bindingSHA256": fingerprint(body)}


class CitationAliases:
    """One registry per answering session. Only explicit source receipts are persisted with a final answer."""

    def __init__(self, reserved=()):
        self.reserved = set(reserved)
        self.issued = {}
        self.by_target = {}
        self.next_number = 1

    def issue(self, canonical):
        if canonical not in self.by_target:
            alias = f"R{self.next_number}"
            while alias in self.reserved:
                self.next_number += 1
                alias = f"R{self.next_number}"
            self.next_number += 1
            self.issued[alias] = canonical
            self.by_target[canonical] = alias
        return self.by_target[canonical]

    def map_rows(self, citations):
        return {doc: {number: self.issue(target) for number, target in rows.items()} for doc, rows in citations.items()}

    def canonical(self, alias):
        if not isinstance(alias, str) or unwrap(alias.strip()) not in self.issued:
            raise ValueError("Unknown row alias in this answering session")
        return self.issued[unwrap(alias.strip())]

    def bind_answer(self, answer):
        if not isinstance(answer, str):
            raise ValueError("Supply answer text with its issued bracketed row citations")
        return render_binding(answer, self.issued)


def bound_target(citation, binding):
    if not isinstance(binding, dict) or not isinstance(binding.get("answer"), str):
        raise ValueError("Supply the original saved answer binding for this row alias")
    links = binding.get("citations")
    if not isinstance(links, dict) or not all(
        isinstance(a, str) and ALIAS.fullmatch(a) and isinstance(t, str) for a, t in links.items()
    ):
        raise ValueError("Invalid saved answer citations")
    if render_binding(binding["answer"], links) != binding:
        raise ValueError("Saved answer or citation binding changed")
    if citation not in links:
        raise ValueError("This row alias does not belong to the saved answer")
    return links[citation]


class CompactRowServer(RowHeaderServer):
    """Keep short model-facing aliases scoped to a session and durable locators scoped to a source revision."""

    def __init__(self, corpus, max_calls=None, *, library_id=None):
        super().__init__(corpus, max_calls=max_calls)
        self.library_id = str(Path(corpus).resolve()) if library_id is None else library_id
        if not isinstance(self.library_id, str) or not self.library_id.strip():
            raise ValueError("Supply a nonempty library identity")
        docs = {s.document.name: s.document for s in self.library.sections.values()}
        self.doc_keys = {
            name: fingerprint(["table-source-v1", self.library_id, name, d.sha256]) for name, d in docs.items()
        }
        self.by_doc_key = {key: name for name, key in self.doc_keys.items()}
        if len(self.doc_keys) != len(self.by_doc_key):
            raise ValueError("Ambiguous document fingerprint in this library")
        # Documents can themselves contain codes such as [R1]. Never assign those as reader handles.
        used = {
            alias for doc in docs.values() for line in doc.lines for alias in re.findall(r"\bR[1-9][0-9]{0,11}\b", line)
        }
        self.citation_aliases = CitationAliases(used)
        self.tools["bind_answer_citations"] = (
            "Save the final answer and its durable citation targets. Keep the returned binding with the answer.",
            {"answer": {"type": "string"}},
            ["answer"],
        )
        self.tools["open_row_citation"] = (
            "Open a permanent table citation, or pass its short alias and the original saved answer binding.",
            {"citation": ALIAS_ARG, "binding": {"type": "object"}},
            ["citation"],
        )

    def target(self, doc, row):
        key = self.doc_keys[doc]
        header = self.local.tables[doc, row]
        check = fingerprint(["table-row-v1", key, header.number, row])[:24]
        return f"table1-{key}-{row}-{check}"

    def coordinates(self, target):
        match = TARGET.fullmatch(target)
        doc = self.by_doc_key.get(match[1]) if match else None
        if not doc:
            raise ValueError("Unknown table citation in this library or document revision")
        row = int(match[2])
        if (doc, row) not in self.row_index or self.target(doc, row) != target:
            raise ValueError("Table citation coordinates do not match the pinned source")
        return doc, row

    def _local_context(self, query):
        packet = super()._local_context(query)
        if "rowCitations" in packet:
            packet["rowCitations"] = {
                doc: {n: self.citation_aliases.issue(self.target(doc, int(n))) for n in rows}
                for doc, rows in packet["rowCitations"].items()
            }
        return packet

    def bind_answer(self, answer):
        return self.citation_aliases.bind_answer(answer)

    def call(self, name, args):
        if name == "bind_answer_citations":
            if not isinstance(args, dict) or set(args) != {"answer"}:
                raise ValueError("Supply only the final answer text")
            return self.bind_answer(args["answer"])
        if name != "open_row_citation":
            return super().call(name, args)
        if self.remaining == 0:
            raise ValueError("Retrieval allowance reached")
        if (
            not isinstance(args, dict)
            or set(args) not in ({"citation"}, {"citation", "binding"})
            or not isinstance(args["citation"], str)
        ):
            raise ValueError("Supply a durable citation or a row alias with its saved answer binding")
        citation = unwrap(args["citation"].strip())
        if ALIAS.fullmatch(citation):
            citation = bound_target(citation, args.get("binding"))
        elif "binding" in args:
            raise ValueError("Use a saved binding with a short alias only")
        doc, row = self.coordinates(citation)
        header = self.local.tables[doc, row]
        if self.remaining is not None:
            self.remaining -= 1
        return {
            "kind": "table_row_with_headers",
            "citation": citation,
            "sources": [
                header.section.evidence(header.number, header.number),
                self.owners[doc, row].evidence(row, row),
            ],
        }

    def handle(self, message):
        response = super().handle(message)
        if response and (result := response.get("result")):
            if "instructions" in result:
                result["instructions"] = result["instructions"].removesuffix(" " + ROW_HELP) + " " + COMPACT_HELP
            packet = result.get("structuredContent", {})
            if "rowCitations" in packet:
                view = {k: v for k, v in packet.items() if k != "rowCitations"}
                view.update(sources=annotated_sources(packet), citationGuide=COMPACT_HELP)
                result["content"] = [{"type": "text", "text": encoded(view)}]
        return response

    def session_record(self):
        fields = {
            "kind": "table_alias_session",
            "library": self.library_id,
            "citations": dict(self.citation_aliases.issued),
        }
        return {**fields, "sessionSHA256": fingerprint(fields)}

    def restore_session(self, record):
        if self.citation_aliases.issued or not isinstance(record, dict):
            raise ValueError("Restore into a fresh reader from a valid alias session")
        body = {k: v for k, v in record.items() if k != "sessionSHA256"}
        if (
            set(body) != {"kind", "library", "citations"}
            or body["kind"] != "table_alias_session"
            or body["library"] != self.library_id
            or fingerprint(body) != record.get("sessionSHA256")
        ):
            raise ValueError("Session record changed or belongs to another library")
        links = body["citations"]
        if not isinstance(links, dict) or not all(
            isinstance(a, str) and ALIAS.fullmatch(a) and isinstance(t, str) for a, t in links.items()
        ):
            raise ValueError("Invalid alias session citations")
        for target in links.values():
            self.coordinates(target)
        if len(set(links.values())) != len(links):
            raise ValueError("Duplicate citation target in alias session")
        self.citation_aliases.issued.update(links)
        self.citation_aliases.by_target.update((v, k) for k, v in links.items())
        self.citation_aliases.next_number = 1 + max((int(k[1:]) for k in links), default=0)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True, help="Directory of published Markdown snapshots")
    cli.add_argument("--library-id", help="Stable library namespace. The default is the canonical corpus directory.")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--search", metavar="QUESTION")
    mode.add_argument("--bind-answer", metavar="TEXT")
    mode.add_argument("--open", metavar="CITATION")
    cli.add_argument("--save-session", type=Path, help="Save the alias registry from this search, for --bind-answer")
    cli.add_argument("--session", type=Path, help="Restore the session that issued this answer's labels")
    cli.add_argument("--binding", type=Path, help="JSON returned by --bind-answer, required to open a short label")
    args = cli.parse_args()
    if args.bind_answer is not None and not args.session:
        cli.error("--bind-answer requires the issuing --session")
    if (args.save_session and args.search is None) or (args.binding and args.open is None):
        cli.error("Use --save-session with --search and --binding with --open")
    try:
        server = CompactRowServer(args.corpus, library_id=args.library_id)
        if args.session:
            server.restore_session(json.loads(args.session.read_text()))
        if args.bind_answer is not None:
            print(encoded(server.bind_answer(args.bind_answer)))
        elif args.open is not None:
            payload = {"citation": args.open}
            if args.binding:
                payload["binding"] = json.loads(args.binding.read_text())
            print(encoded(server.call("open_row_citation", payload)))
        elif args.search is not None:
            packet = server.call("search_passages", {"query": args.search})
            if "rowCitations" in packet:
                print(COMPACT_HELP)
            for source in annotated_sources(packet):
                print(f"[{source['citation']}] " + " / ".join(source["heading_path"]))
                print(source["text"].rstrip("\r\n"))
            if args.save_session:
                args.save_session.write_text(encoded(server.session_record()) + "\n")
        else:
            serve(server)
    except (OSError, ValueError) as exc:
        cli.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
