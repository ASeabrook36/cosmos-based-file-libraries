"""Report what the local reader can recognize in an extracted file library and query sample."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from demo.library_transfer.citations import TableCitations
from demo.library_transfer.link_reach.gate import TitleLinkGate
from demo.library_transfer.reader.engine import HEADING, clean, slices
from demo.library_transfer.scoped.reader import Resolver


@dataclass(frozen=True)
class TextPart:
    doc: str
    text: str
    head: bool


@dataclass
class Snapshot:
    lines: dict = field(default_factory=dict)
    titles: dict = field(default_factory=dict)
    digests: dict = field(default_factory=dict)
    atoms: list = field(default_factory=list)


def inspect(corpus, questions=None):
    if not corpus.is_dir():
        raise ValueError("Expected an extracted library directory")
    source = Snapshot()
    authored = {}
    sections = 0
    skipped = Counter()
    for path in sorted(corpus.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Library contains a symbolic link: {path.relative_to(corpus)}")
        if not path.is_file() or (questions is not None and path.resolve() == questions.resolve()):
            continue
        if path.suffix.lower() not in {".md", ".markdown", ".txt"}:
            skipped[path.suffix.lower() or "(none)"] += 1
            continue
        doc = path.relative_to(corpus).as_posix()
        raw = path.read_bytes()
        source.digests[doc] = hashlib.sha256(raw).hexdigest()
        lines = raw.decode("utf-8-sig").splitlines()
        source.lines[doc] = lines
        for line in lines:
            heading = HEADING.match(line)
            if heading:
                sections += 1
                if len(heading[1]) == 1 and doc not in authored:
                    authored[doc] = clean(heading[2])
            source.atoms.extend(TextPart(doc, line[a:b], bool(heading)) for a, b in slices(line))
        source.titles[doc] = authored.get(doc, path.stem)
    gate = TitleLinkGate(source)
    tables = TableCitations(source)
    answer = dict(
        sourceFiles=len(source.lines),
        authoredTitles=len(authored),
        headings=sections,
        filesParticipatingInTitleMentions=len(gate.connected),
        filesWithDeclaredTableHeaders=len({d for d, _ in tables.by_row}),
        rowsWithVerifiedHeaderCitations=len(tables.by_row),
        skippedFileTypes=dict(skipped),
    )
    if questions is None:
        return answer
    text = questions.read_text(encoding="utf-8-sig")
    values = json.loads(text) if questions.suffix.lower() == ".json" else [v for v in text.splitlines() if v.strip()]
    if not isinstance(values, list):
        raise ValueError("The query file must contain a JSON list or one question per text line")
    resolver = Resolver(source.titles, {doc: {"title": t} for doc, t in authored.items()})
    routes = []
    for i, item in enumerate(values):
        query = item.get("question") if isinstance(item, dict) else item
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"Missing question at item {i + 1}")
        doc = resolver.resolve(query).document
        route = "linked" if not doc and gate.applies(query) else "nearby"
        routes.append(
            dict(id=item.get("id", i + 1) if isinstance(item, dict) else i + 1, reader=route, scopedDocument=doc)
        )
    active = sum(r["reader"] == "linked" for r in routes)
    answer.update(
        questions=len(routes),
        linkedQuestions=active,
        linkedGainCeilingPercentagePoints=round(100 * active / len(routes), 2) if routes else None,
        interpretation=(
                "The ceiling assumes every eligible question switches from wrong to right. "
                "Actual accuracy requires paired answers."
            ),
        routes=routes,
    )
    return answer


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True, help="Local extracted Markdown or UTF-8 text files")
    cli.add_argument("--questions", type=Path, help="Optional JSON list or text file containing one question per line")
    args = cli.parse_args()
    print(json.dumps(inspect(args.corpus, args.questions), indent=2, ensure_ascii=False))
