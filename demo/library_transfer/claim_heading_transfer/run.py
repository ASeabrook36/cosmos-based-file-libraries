"""Source-proven heading paths on identical sealed passage anchors. No encoder or reranking."""

import argparse
import gzip
import re
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from demo.library_transfer.claim_evidence import heading_only as frozen
from demo.library_transfer.claim_evidence import reader, search
from demo.library_transfer.claim_transfer import material
from demo.library_transfer.claim_transfer.project import Binding
from demo.library_transfer.claim_transfer.trial import sha, verified
from demo.library_transfer.eval import study

OUT = study.RECORDS / "typed-heading-transfer"


class OriginalHeadings:
    # Reuse the shipped context and packing exactly. Only the native source importer differs.
    context = frozen.Headings.context

    def __init__(self, pages, panel):
        self.pages = pages
        self.sections = []
        if panel != "Public40":
            provenance = {r["document"]: r for r in study.read(material.MIXED / panel / "provenance.json")}
            raw_nq = material.revision_docs(panel)
        for i, p in enumerate(pages):
            text = p["text"]
            native = {}
            if panel != "Public40" and provenance.get(p["document"], {}).get("namespace") == "nq-revision":
                meta = provenance[p["document"]]
                raw = raw_nq[str(meta["upstream"])]
                assert sha(raw["html"]) == meta["htmlSHA256"]
                binding = Binding(p["document"], p["title"], text)
                material.wiki_revision(binding, raw)
                native = {(m.start, m.end): m.depth for m in binding.marks if m.kind == "section"}
            starts = []
            paths = []
            stack = []
            for el in p["elements"].values():
                if el["kind"] != "section":
                    continue
                a, b = el["start"], el["end"]
                origin = el["origin"]
                value = text[a:b]
                path = ()
                if origin == "published paper structure":
                    if a == len(p["title"]) + 2 and value == "Abstract":
                        continue
                    path = tuple(value.split(" ::: "))
                    depth = len(path)
                elif origin == "native table section":
                    depth = 1
                elif origin.startswith("original agency h"):
                    depth = int(origin[-1])
                elif origin == "original agency DOM heading":
                    line = text[text.rfind("\n", 0, a) + 1 : a]
                    assert re.fullmatch(r"#{1,6} ", line)
                    depth = len(line) - 1
                elif origin == "native HTML heading":
                    depth = native[a, b]
                else:
                    raise ValueError(origin)
                while stack and (
                    stack[-1][0] >= depth or (path and stack[-1][2] and path[: len(stack[-1][2])] != stack[-1][2])
                ):
                    stack.pop()
                stack.append((depth, reader.Span(i, a, b), path))
                starts.append(a)
                paths.append(tuple(s for _, s, _ in stack))
            assert starts == sorted(set(starts))
            self.sections.append((starts, paths))


def native_map(index):
    return [
        {
            "document": p["document"],
            "paths": [[a, [[v.start, v.end] for v in path]] for a, path in zip(*section, strict=True)],
        }
        for p, section in zip(index.pages, index.sections, strict=True)
    ]


def newly_seen(previous, view):
    bydoc = defaultdict(list)
    for blk in previous:
        for d, a, b in blk:
            bydoc[d].append((a, b))
    new = defaultdict(list)
    for blk in view:
        for d, a, b in blk:
            new[d].extend((r.start, r.end) for r in reader.gaps(reader.Span(d, a, b), bydoc[d]))
    return new


def run(panel):
    base = material.OUT / panel
    sources = base / "sources.json.gz"
    seal = base / "source-lock.json"
    assert study.filehash(sources) == study.read(seal)["sources"]
    pages = search.load(sources)
    bydoc = {p["document"]: i for i, p in enumerate(pages)}
    folder = OUT / panel
    files = [
        Path(__file__),
        Path(__file__).with_name("protocol.md"),
        Path(frozen.__file__),
        Path(reader.__file__),
        Path(material.__file__),
        Path(search.__file__),
    ]
    study.write_once(
        folder / "reader-lock.json",
        dict(
            source=study.filehash(seal),
            files={str(f.relative_to(study.TRIAL)): study.filehash(f) for f in files},
            ranks={s: study.filehash(base / s / "rank-lock.json") for s in ("library", "supplied")},
        ),
    )
    t = perf_counter()
    index = OriginalHeadings(pages, panel)
    seconds = perf_counter() - t
    entries = native_map(index)
    search.store(folder / "heading-map.json.gz", entries)
    allheads = {
        d: {(r.start, r.end) for path in paths for r in path} for d, (_starts, paths) in enumerate(index.sections)
    }
    if not (folder / "install.json").exists():
        study.write_once(
            folder / "install.json",
            dict(
                projectionSeconds=seconds,
                documents=len(entries),
                documentsWithHeadings=sum(bool(p["paths"]) for p in entries),
                documentsWithNestedPaths=sum(any(len(path) > 1 for _, path in p["paths"]) for p in entries),
                headings=sum(len(e["paths"]) for e in entries),
                compressedOffsetMapBytes=len(gzip.compress(search.encoded(entries), mtime=0)),
                map=study.filehash(folder / "heading-map.json.gz"),
            ),
        )
    for mode in ("library", "supplied"):
        parent = base / mode
        dest = folder / mode
        rank = study.read(parent / "rank-lock.json")
        hashes = {}
        for n, (file, h) in enumerate(rank["archives"].items()):
            assert study.filehash(parent / file) == h
            old = search.load(parent / file)
            target = dest / file
            if not target.exists():
                cases = {}
                for key, v in old["cases"].items():
                    arm, cap = key.split("/")
                    cap = int(cap)
                    if arm not in frozen.BASES:
                        continue
                    orig = [[[bydoc[d], a, b] for d, a, b in block] for block in v["blocks"]]
                    methods = frozen.VARIANTS[n % 4 :] + frozen.VARIANTS[: n % 4]
                    for method in methods:
                        t = perf_counter()
                        packet = frozen.package(index, orig, cap, method)
                        ms = (perf_counter() - t) * 1000
                        out = verified(pages, packet)
                        assert out["tokens"] <= cap
                        if old["allowed"] is not None:
                            assert all(d in old["allowed"] for blk in out["blocks"] for d, a, b in blk)
                        if method == "original":
                            assert all(out[k] == v[k] for k in ("sha256", "tokens", "blocks"))
                        extra = newly_seen(orig, packet.blocks)
                        added_heads = []
                        new_chars = sum(b - a for spans in extra.values() for a, b in spans)
                        for d, spans in extra.items():
                            for a, b in allheads[d]:
                                if any(x < b and a < y for x, y in spans):
                                    gained = sum(max(0, min(b, y) - max(a, x)) for x, y in spans)
                                    added_heads.append([pages[d]["document"], a, b, gained])
                        cases[f"{arm}/{cap}/{method}"] = dict(
                            **out,
                            addMs=ms,
                            ms=v["ms"] + (ms if method != "original" else 0),
                            original=v["sha256"],
                            newChars=new_chars,
                            originalHeadingGains=added_heads,
                        )
                search.store(target, dict(id=old["id"], allowed=old["allowed"], cases=cases))
            hashes[file] = study.filehash(target)
        study.write_once(
            dest / "rank-lock.json",
            dict(
                packets=hashes,
                reader=study.filehash(folder / "reader-lock.json"),
                originalRanks=study.filehash(parent / "rank-lock.json"),
                headingMap=study.filehash(folder / "heading-map.json.gz"),
            ),
        )
        print("Sealed", panel, mode, len(hashes), "x32", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=material.PANELS)
    run(cli.parse_args().panel)
