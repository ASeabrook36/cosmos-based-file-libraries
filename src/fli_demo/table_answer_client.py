"""Search a local library normally, then bind or reopen the line citations in the resulting answer."""

import argparse
import json
import re
from contextlib import ExitStack
from pathlib import Path

from .compact_table_citations_mcp import fingerprint
from .native_table_citations_mcp import NativeTableCitationServer
from .native_table_line_open import NativeTableLineOpener
from .table_line_open import TableLineOpener
from .tabular_library_mcp import TabularServer


def complete_reference(answer, link):
    """The pilot recognized line syntax. A hosted click also requires an unambiguous citation boundary."""
    prefix = answer[: link["start"]].rstrip().rstrip("`").rstrip()
    suffix = answer[link["end"] :].lstrip("`")
    if (
        prefix
        and prefix[-1] not in "[({,;:|【（［"
        and not re.search(r"(?:^|\s)(?:see(?: also)?|sources?)$", prefix, re.I)
    ):
        return False
    if re.match(r"\s*[-–—/#:+]|\.\d", suffix):
        return False
    if re.match(r"\s*(?:to|through|thru|until)\s*(?:lines?\s+|L)?[1-9]\d*\b", suffix, re.I):
        return False
    if re.search(r":\s*\d", link["reference"]):
        # A colon and a number in ordinary prose can describe a value rather than a source line.
        if not prefix or prefix[-1] not in "[({" or not re.match(r"^\s*[\])}]", suffix):
            return False
    return True


NEXT_RANGE = re.compile(
    r"\s*(?:[,;]|\band\b)\s*(?P<span>(?:lines?\s+|L)?(?P<first>[1-9]\d{0,8})"
    r"(?:\s*[-–—]\s*L?(?P<last>[1-9]\d{0,8}))?)(?![\w\-–—])",
    re.I,
)


def citation_list(answer, link, opener, visible, document):
    """Bind each printed range in a same-document list only when the entire list is recognized."""
    links = [link]
    end = link["end"]
    while match := NEXT_RANGE.match(answer, end):
        if len(links) >= 40:
            return []
        reference = f"{document}:L{match['first']}-L{match['last'] or match['first']}"
        targets = opener.bind(reference, visible)["links"]
        if len(targets) != 1:
            return []
        start, end = match.span("span")
        links.append(dict(targets[0], start=start, end=end, reference=answer[start:end], format=link["format"]))
    if len(links) > 1 and not re.match(r"^\s*[])}】）］]", answer[end:]):
        return []
    return links


class TableAnswerBindings:
    """Bind and reopen the evidence already delivered in one answer's library."""

    def __init__(self, library_id, markdown, office=None):
        self.library_id = library_id
        self.markdown = markdown
        self.office = office
        self.delivered = {}

    def bind(self, answer):
        visible = self.delivered.values()
        links = [dict(format="markdown", **link) for link in self.markdown.bind(answer, visible)["links"]]
        if self.office:
            links.extend(dict(format="office", **link) for link in self.office.bind(answer, visible)["links"])
        verified = []
        for link in sorted(links, key=lambda link: link["start"]):
            if complete_reference(answer, link):
                document = self.markdown.references.fullmatch(link["reference"])["doc"]
                opener = self.markdown if link["format"] == "markdown" else self.office
                verified.extend(citation_list(answer, link, opener, visible, document))
        saved = {"library": self.library_id, "answer": answer, "links": verified}
        return {**saved, "bindingSHA256": fingerprint(saved)}

    def open(self, binding, n):
        if not isinstance(binding, dict) or set(binding) != {"library", "answer", "links", "bindingSHA256"}:
            raise ValueError("Invalid saved answer")
        saved = {k: v for k, v in binding.items() if k != "bindingSHA256"}
        if fingerprint(saved) != binding["bindingSHA256"]:
            raise ValueError("The saved answer binding changed")
        if binding["library"] != self.library_id or type(n) is not int or not 1 <= n <= len(binding["links"]):
            raise ValueError("Choose a saved link from the selected library")
        link = binding["links"][n - 1]
        if binding["answer"][link["start"] : link["end"]] != link["reference"]:
            raise ValueError("The saved answer no longer matches the selected reference")
        if link["format"] == "office" and self.office:
            return self.office.open(link)
        if link["format"] == "markdown":
            return self.markdown.open(link["target"])
        raise ValueError("The selected original format is unavailable")


class TableAnswerClient(TableAnswerBindings):
    """Answer-scoped client; the source rows it delivers are the only ones eligible for a binding."""

    def __init__(self, corpus, library_id, *, originals=None):
        self.reader = TabularServer(corpus)
        self._cleanup = ExitStack()
        self._cleanup.callback(self.reader.library.db.close)
        if self.reader.grid:
            self._cleanup.callback(self.reader.grid.db.close)
        try:
            markdown = TableLineOpener(corpus, library_id)
            office = None
            if originals is not None:
                native = NativeTableCitationServer(corpus, originals, library_id=library_id)
                self._cleanup.callback(native.close)
                office = NativeTableLineOpener(native)
        except BaseException:
            self.close()
            raise
        super().__init__(library_id, markdown, office)

    def close(self):
        self._cleanup.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def search(self, query):
        packet = self.reader.call("search_passages", {"query": query})
        for s in packet["sources"]:
            self.delivered[s["citation"]] = s
        return packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--library-id", required=True)
    parser.add_argument("--originals", type=Path, help="Native original files for a published Office library")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--search", action="append", help="Search the same library; may repeat to reproduce a trajectory"
    )
    modes.add_argument("--open", type=Path, help="Open a reference from a previously saved binding")
    parser.add_argument("--answer", help="Bind this answer to the source lines actually returned by the searches")
    parser.add_argument("--link-number", type=int, default=1)
    args = parser.parse_args()
    with TableAnswerClient(args.corpus, args.library_id, originals=args.originals) as client:
        if args.open:
            if args.answer is not None:
                parser.error("--answer requires --search")
            result = client.open(json.loads(args.open.read_bytes()), args.link_number)
        else:
            packets = [client.search(q) for q in args.search]
            result = client.bind(args.answer) if args.answer is not None else packets
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
