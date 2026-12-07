"""Present a finished local-reader answer with verified table citations, outside the model's context."""

from __future__ import annotations

import html
import json
import time
from contextlib import ExitStack
from pathlib import Path
from zipfile import BadZipFile

from .native_table_citations_mcp import NativeTableCitationServer
from .native_table_line_open import NativeTableLineOpener
from .source_view import expand
from .table_answer_client import TableAnswerBindings
from .table_line_open import TableLineOpener


def visible_sources(calls):
    """Only text actually returned by a successful tool call can establish a visible source row."""
    for call in calls:
        result = call.get("result")
        if call.get("status") != "completed" or call.get("error") or not isinstance(result, dict):
            continue
        if result.get("isError") or result.get("is_error"):
            continue
        for block in result.get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "text":
                continue
            try:
                packet = json.loads(block["text"])
                if not isinstance(packet, dict):
                    continue
                if "documents" in packet and packet.get("kind") == "source_passages":
                    packet = expand(packet)
            except (ValueError, TypeError, KeyError):
                # A transport can clip the displayed JSON while retaining the full structured payload.
                continue
            rows = packet.get("sources", [])
            if isinstance(rows, list):
                yield from (row for row in rows if isinstance(row, dict))


class CitedFiles:
    """A directory view for the Markdown parser, limited to already delivered filenames in this answer."""

    def __init__(self, corpus, documents):
        self.parent = corpus.parent  # Governing Office sidecars remain relative to the real corpus.
        self.files = tuple(path for name in documents if not (path := corpus / name).is_symlink() and path.is_file())

    def glob(self, pattern):
        return (path for path in self.files if path.match(pattern))


def present_answer(corpus, trace, *, library_id=None, originals=None, verified=True):
    """Return revision-pinned bindings and openings for the answer's own original citations."""
    result = {"mode": "verified" if verified else "literal", "binding": None, "openings": []}
    if not verified or not trace.get("answer") or trace.get("attemptStatus", "completed") != "completed":
        return result
    rows = list(visible_sources(trace.get("calls", [])))
    # Every recognized pipe table (and the supported native grid header) visibly contains columns.
    # Rejecting prose here avoids opening library files for a prose answer.
    names = {
        name
        for row in rows
        if isinstance(name := row.get("document"), str)
        and name
        and Path(name).name == name
        and "\x00" not in name
        and name.endswith(".md")
        and name in trace["answer"]
        and isinstance(row.get("text"), str)
        and "|" in row["text"]
    }
    if not names:
        return result
    revisions = {
        name: {
            row.get("source_sha256")
            for row in rows
            if row.get("document") == name and isinstance(row.get("source_sha256"), str)
        }
        for name in names
    }
    names = {name for name, revision in revisions.items() if len(revision) == 1}
    if not names:
        return result
    corpus = Path(corpus)
    library = library_id if library_id is not None else str(corpus.resolve())
    provenance = corpus.parent / "provenance" / "library.json"
    native_docs = set()
    if provenance.is_file():
        try:
            manifest = json.loads(provenance.read_bytes())
            native_docs = {name for name, entry in manifest["snapshots"].items() if entry["kind"] != ".md"}
        except (OSError, KeyError, TypeError, ValueError) as exc:
            return {**result, "unavailable": f"Cannot verify the source manifest: {exc}"}
    candidate = corpus.parent / "originals"
    if originals is None and native_docs and candidate.is_dir():
        originals = candidate
    try:
        with ExitStack() as stack:
            markdown = TableLineOpener(CitedFiles(corpus, names), library)
            markdown.markdown.difference_update(native_docs)
            office = None
            if originals is not None and names & native_docs:
                try:
                    native = NativeTableCitationServer(corpus, Path(originals), library_id=library)
                    stack.callback(native.close)
                    office = NativeTableLineOpener(native)
                except (OSError, KeyError, TypeError, ValueError, BadZipFile) as exc:
                    result["unavailable"] = f"Cannot verify Office originals: {exc}"
            client = TableAnswerBindings(library, markdown, office)
            for row in rows:
                if row.get("document") not in names:
                    continue
                try:
                    # Require the same filename, source hash, section, full line range and exact text.
                    first, last = row["start_line"], row["end_line"]
                    if type(first) is not int or type(last) is not int:
                        continue
                    client.markdown.context.visible((row,))
                    ref = f"{row['document']}:L{first}-L{last}"
                    if row.get("citation") == ref:
                        client.delivered[ref] = row
                except (KeyError, TypeError, ValueError):
                    continue
            bound = client.bind(trace["answer"])
            opened = [client.open(bound, n) for n in range(1, len(bound["links"]) + 1)]
            result.update(binding=bound, openings=opened)
    except (OSError, KeyError, TypeError, ValueError, BadZipFile) as exc:
        result["unavailable"] = f"Cannot verify table citations: {exc}"
    return result


def evidence_text(opening):
    if isinstance(opening, dict):
        return "\n".join(
            f"{source['citation']}\n{source['text'].rstrip()}" for source in (opening["header"], opening["row"])
        )
    lines = []
    for receipt in opening:
        native = receipt["native"]
        place = native.get("sheet") or f"Table {native['table']}"
        lines.append(f"{native['file']} · {place} · row {native['physicalRow']}")
        headings = {cell["address"]: cell["text"] for cell in native["headerCells"]}
        for cell, refs in zip(native["dataCells"], native["columnHeaderPaths"], strict=True):
            path = " / ".join(f"{ref} {headings[ref]}" for ref in refs)
            lines.append(f"{path} → {cell['address']} {cell['text']}")
    return "\n".join(lines)


def answer_html(trace):
    presentation = trace["tableCitations"]
    answer = trace["answer"]
    segments, cards = [], []
    cursor = 0
    binding = presentation.get("binding") or {"links": []}
    for n, (link, opened) in enumerate(zip(binding["links"], presentation["openings"], strict=True), 1):
        start, end = link["start"], link["end"]
        if start < cursor or answer[start:end] != link["reference"]:
            raise ValueError("Saved citation offsets differ from the answer")
        segments.extend(
            (html.escape(answer[cursor:start]), f'<a href="#source-{n}">{html.escape(link["reference"])}</a>')
        )
        cards.append(
            f'<section id="source-{n}"><h2>{html.escape(link["reference"])}</h2>'
            f"<pre>{html.escape(evidence_text(opened))}</pre></section>"
        )
        cursor = end
    segments.append(html.escape(answer[cursor:]))
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Local reader answer</title><style>body{max-width:68rem;margin:2rem auto;padding:0 1rem;"
        "font:1rem/1.6 system-ui,sans-serif;color:#182c39}h1,h2{line-height:1.25}article,pre{white-space:pre-wrap;"
        "overflow-wrap:anywhere}section{padding:.5em 1em;background:#f3f6f5;margin:1rem 0}section:target{"
        "outline:2px solid #146452}a{color:#005b4b}</style><main><h1>"
        + html.escape(trace["question"])
        + "</h1><article>"
        + "".join(segments)
        + "</article>"
        + "".join(cards)
        + "</main></html>\n"
    )


def add_options(parser):
    parser.add_argument("--originals", type=Path, help="Original Office files for this published corpus")
    parser.add_argument("--library-id", help="Stable library identity for saved citations; defaults to the corpus path")
    parser.add_argument("--literal-citations", action="store_true", help="Keep ordinary source line openings")


def source_view_path(path):
    return path.with_suffix(".html") if path.suffix.lower() == ".json" else path.with_name(path.name + ".sources.html")


def save_presentation(corpus, trace, path, *, library_id=None, originals=None, verified=True):
    started = time.perf_counter()
    trace["tableCitations"] = present_answer(
        corpus, trace, library_id=library_id, originals=originals, verified=verified
    )
    trace["tableCitationSeconds"] = time.perf_counter() - started
    if path is not None:
        path.write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if trace["tableCitations"]["openings"]:
            source_view_path(path).write_text(answer_html(trace), encoding="utf-8")


def print_openings(trace, path, *, stream):
    presentation = trace["tableCitations"]
    if presentation.get("unavailable"):
        print(presentation["unavailable"], file=stream)
    if not presentation["openings"]:
        return
    if path is not None:
        print("Verified table sources: " + str(source_view_path(path).resolve()), file=stream)
        return
    for opened in presentation["openings"]:
        print(evidence_text(opened), file=stream)
