"""Render original passage hits with a source-authored heading path under the same token cap."""

import argparse
import bisect
import gzip
import json
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import page, reader, search, select

BASES = ("flat190", "near190", "flat425", "near425")
VARIANTS = ("original", "nearest", "path", "preceding")
OUT = study.root_for("claim-heading-only")


class Headings:
    def __init__(self, sources):
        self.pages = []
        self.lookup = []
        self.sections = []
        for doc, source in enumerate(sources):
            self.pages.append(page.build(source))
            elements = self.pages[-1]["elements"]
            spans = sorted((v["start"], v["end"], k) for k, v in elements.items() if v["end"] > v["start"])
            self.lookup.append(([a for a, _, _ in spans], spans))
            stack, starts, paths = [], [], []
            for ident in source["order"]:
                if not ident.startswith("section_"):
                    continue
                span = elements[ident]
                page.level_path(stack, int(source[ident]["level"]), reader.Span(doc, span["start"], span["end"]))
                starts.append(span["start"])
                paths.append(tuple(s for _, s in stack if s.start < s.end))
            self.sections.append((starts, paths))

    def context(self, body, variant, seen):
        first = body[0]
        doc = first.doc
        text = self.pages[doc]["text"]
        start = first.start
        while start < first.end and text[start].isspace():
            start += 1
        starts, paths = self.sections[doc]
        i = bisect.bisect_right(starts, start) - 1
        if i < 0:
            return []
        path = paths[i][-1:] if variant == "nearest" else paths[i]
        # Leave a heading printed inside a returned passage at its original location.
        path = [s for s in path if not any(s.start < b.end and b.start < s.end for b in body)]
        path = [s for s in path if not any(a <= s.start and s.end <= b for a, b in seen)]
        if variant != "preceding" or not path:
            return path
        allowance = tokens("\n".join(text[s.start : s.end] for s in path))
        # Choose an unbroken, previously unseen suffix immediately before this excerpt.
        end = first.start
        limit = max((min(b, end) for a, b in seen if a < end), default=0)
        lo, hi = max(limit, end - 32 * allowance), end
        while lo < hi:
            mid = (lo + hi) // 2
            if tokens(text[mid:end]) <= allowance:
                hi = mid
            else:
                lo = mid + 1
        return [reader.Span(doc, lo, end)] if lo < end else []


def corpus(base):
    docs = study.read(base / "library.json")

    def originals():
        for item in docs:
            blob = gzip.decompress((base / "sources" / (item["sha256"] + ".json.gz")).read_bytes())
            assert select.digest(blob) == item["sha256"]
            yield json.loads(blob)

    return Headings(originals())


def package(index, blocks, cap, variant):
    packet = reader.Packet(index.pages)
    for block in blocks:
        body = [reader.Span(*s) for s in block]
        d = body[0].doc
        if variant == "original":
            assert packet.add(body, cap)
            continue
        if packet.used >= cap:
            break
        prefix = index.context(body, variant, packet.seen[d])
        before = len(packet.seen[d])
        if not packet.add([*prefix, *body], cap, trim=True):
            continue
        if prefix and not any(a < b.end and b.start < z for _, a, z in packet.blocks[-1] for b in body):
            # No source body fit after the headings. Restore the unadorned passage instead.
            packet.blocks.pop()
            packet.parts.pop()
            del packet.seen[d][before:]
            packet.used = tokens("\n\n".join(packet.parts))
            packet.add(body, cap, trim=True)
    return packet


def run(base, dest, panel):
    loc = base / panel
    output = dest / panel
    upstream = study.read(loc / "search/complete.json")
    files = (
        Path(__file__),
        select.HERE / "heading_only.md",
        Path(reader.__file__),
        Path(search.__file__),
        Path(page.__file__),
    )
    study.write_once(
        output / "reader-lock.json",
        dict(
            implementation={p.name: study.filehash(p) for p in files},
            upstream=study.filehash(loc / "search/complete.json"),
            inputs={p: study.filehash(loc / p) for p in ("library.json", "questions.json")},
            bases=list(BASES),
            variants=list(VARIANTS),
        ),
    )
    if (output / "complete.json").exists():
        complete = study.read(output / "complete.json")
        assert all(study.filehash(output / (k + ".json.gz")) == v for k, v in complete["packets"].items())
        return
    index = corpus(loc)
    compressed_bytes = len(
        gzip.compress(
            search.encoded(
                [
                    [[offset, [[s.start, s.end] for s in path]] for offset, path in zip(starts, paths, strict=True)]
                    for starts, paths in index.sections
                ]
            ),
            mtime=0,
        )
    )
    hashes = {}
    for n, (qid, sha) in enumerate(upstream["questions"].items()):
        f = loc / "search" / (qid + ".json.gz")
        assert study.filehash(f) == sha
        original = search.load(f)
        target = output / (qid + ".json.gz")
        if not target.exists():
            cases = defaultdict(dict)
            for budget, old in original["cases"].items():
                cap = int(budget)
                for arm in BASES:
                    receipt = old[arm]
                    methods = VARIANTS[n % len(VARIANTS) :] + VARIANTS[: n % len(VARIANTS)]
                    for variant in methods:
                        t = perf_counter()
                        view = package(index, receipt["blocks"], cap, variant)
                        ms = 1000 * (perf_counter() - t)
                        current = dict(
                            **search.visible(index, view), addPackagingMs=ms, oldRetrievalMs=receipt["retrievalMs"]
                        )
                        current["retrievalMs"] = receipt["retrievalMs"] + (ms if variant != "original" else 0)
                        if variant == "original":
                            for key in ("visible", "partial", "sourceTokens", "sha256", "sourceChars"):
                                assert current[key] == receipt[key], (qid, key)
                            assert search.encoded(current["blocks"]) == search.encoded(receipt["blocks"])
                        cases[budget][arm + "-" + variant] = current
            search.store(target, dict(id=qid, cases=cases))
        hashes[qid] = study.filehash(target)
    study.write_once(
        output / "complete.json",
        dict(
            packets=hashes,
            compressedHeadingMapBytes=compressed_bytes,
            reader=study.filehash(output / "reader-lock.json"),
            baselineReplays=len(hashes) * len(BASES) * 2,
        ),
    )
    print(panel, len(hashes), "cases complete", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    cli.add_argument("--input", type=Path, default=select.OUT)
    cli.add_argument("--output", type=Path, default=OUT)
    args = cli.parse_args()
    run(args.input, args.output, args.panel)
