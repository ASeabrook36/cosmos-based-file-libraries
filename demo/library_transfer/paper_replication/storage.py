"""Physical serving indexes and source-token embedding workload on the replication papers."""

from collections import Counter, defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import sha
from demo.library_transfer.paper_tree.nodes import Source, sections, shuffled
from demo.library_transfer.paper_tree.storage import CachedRows, range_bytes
from demo.library_transfer.reader.engine import Hybrid, tokens

from .selection import OUT


def main():
    totals = defaultdict(Counter)
    source = Counter()
    cache = CachedRows()
    for panel in ("A", "B"):
        folder = OUT / "inputs" / panel
        manifest = study.read(folder / "freeze.json")
        for q in study.read(folder / "selection.json"):
            doc = q["paper"] + ".md"
            f = folder / "corpus" / doc
            assert sha(f) == manifest["corpus/" + doc]
            src = Source(f.read_text().removesuffix("\n"))
            blocks, parents = sections(src)
            shifted, _ = shuffled(blocks)
            units = {
                "leaf": src.windows(190, 20),
                "fixed500": src.windows(500, 50),
                "fixed5000": src.windows(5000, 500),
                "authorSection": blocks,
                "matchedSection": shifted,
                "authorAllLevels": parents,
            }
            source.update(
                dict(
                    files=1,
                    sourceTokens=tokens(src.text),
                    sourceBytes=f.stat().st_size,
                    parentRangeBytes=range_bytes(parents, True),
                )
            )
            for name, nodes in units.items():
                texts = [src.text[n.lo : n.hi] for n in nodes]
                index = Hybrid(texts, cache)
                index.db.commit()
                totals[name].update(
                    dict(
                        rows=len(nodes),
                        embeddedSourceTokens=sum(tokens(s) for s in texts),
                        ftsBytes=len(index.db.serialize()),
                        vectorBytes=index.vectors.nbytes,
                        rangeBytes=range_bytes(nodes, name == "authorAllLevels"),
                    )
                )
                index.db.close()
    cache.db.close()
    assert source["files"] == 72
    rows = {}
    for name in (
        "leafOnly",
        "fixed500",
        "fixed5000",
        "authorSection",
        "matchedSection",
        "authorAllLevels",
        "authorTree",
        "wholeAuthorSection",
    ):
        primary = {"leafOnly": "leaf", "authorTree": "leaf", "wholeAuthorSection": "authorSection"}.get(name, name)
        r = totals[primary].copy()
        if name not in ("leafOnly", "authorTree", "wholeAuthorSection"):
            r += totals["leaf"]
        if name == "authorTree":
            r["parentRangeBytes"] = source["parentRangeBytes"]
        r["indexBytes"] = sum(v for k, v in r.items() if k.endswith("Bytes"))
        rows[name] = dict(r)
    out = OUT / "results"
    study.write_once(out / "storage.json", dict(source=source, units=totals, readers=rows))
    body = [
        "# Local serving-index size on the 72 replication papers",
        f"The shared files contain {source['sourceTokens']:,} original text tokens and occupy "
        f"{source['sourceBytes']:,} bytes. Each row counts one serialized local FTS5 index per searched file "
        "and representation, 384-float source vectors, and compact source-range metadata. The anchored section "
        "and fixed-window readers also use the common 190-token index to locate original excerpts. The parent "
        "tree stores original offsets and labels. Every vector came from its frozen content-keyed cache entry.",
        table(
            [
                "Reader",
                "Rows with vectors",
                "Source tokens sent for embedding",
                "Full-text index bytes",
                "Vector bytes",
                "Range and tree bytes",
                "Total bytes",
            ],
            [
                [
                    n,
                    r["rows"],
                    r["embeddedSourceTokens"],
                    r["ftsBytes"],
                    r["vectorBytes"],
                    r["rangeBytes"] + r.get("parentRangeBytes", 0),
                    r["indexBytes"],
                ]
                for n, r in rows.items()
            ],
        ),
        "Source-token totals use the same display tokenizer and include overlap and separate representations. "
        "The actual local embedding model splits these strings into WordPiece windows. These storage measurements "
        "describe the tested per-file implementation. Cosmos storage, request units, and cloud embedding prices "
        "were not measured.",
    ]
    (out / "storage.md").write_text("\n\n".join(body) + "\n")


if __name__ == "__main__":
    main()
