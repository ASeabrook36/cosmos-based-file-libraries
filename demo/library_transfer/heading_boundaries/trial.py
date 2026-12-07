"""Replay all frozen anchor orders and source-qualified controls. Write outcomes only after separate grading."""

import argparse
from pathlib import Path
from time import perf_counter

from demo.library_transfer.claim_evidence import heading_only, reader, search
from demo.library_transfer.claim_heading_transfer import run as mixed
from demo.library_transfer.claim_transfer import material
from demo.library_transfer.claim_transfer.trial import sha
from demo.library_transfer.eval import study

from . import renderer

OUT = study.RECORDS / "heading-boundaries"
CLAIMS = study.RECORDS / "heading-confirm"
CLAIM_PACKETS = study.RECORDS / "heading-confirm-packets"
PANELS = ("MixedA", "MixedB", "Public40", "ClaimA", "ClaimB")


class Projection:
    context = heading_only.Headings.context

    def __init__(self, panel):
        d = material.OUT / panel
        assert study.read(d / "source-lock.json")["sources"] == study.filehash(d / "sources.json.gz")
        self.pages = search.load(d / "sources.json.gz")
        path = mixed.OUT / panel / "heading-map.json.gz"
        assert study.filehash(path) == study.read(mixed.OUT / panel / "install.json")["map"]
        headings = search.load(path)
        self.sections = []
        self.lookup = []
        for i, (p, h) in enumerate(zip(self.pages, headings, strict=True)):
            assert h["document"] == p["document"]
            el = sorted((v["start"], v["end"], k) for k, v in p["elements"].items())
            self.lookup.append(([a for a, b, k in el], el))
            starts = []
            paths = []
            for a, path in h["paths"]:
                starts.append(a)
                paths.append(tuple(reader.Span(i, x, y) for x, y in path))
            self.sections.append((starts, paths))


def fixture(panel):
    if panel.startswith("Claim"):
        loc = CLAIM_PACKETS / panel[-1]
        return heading_only.corpus(CLAIMS / panel[-1]), {"library": (loc, loc / "complete.json")}
    p = panel[-1] if panel.startswith("Mixed") else panel
    return Projection(p), {
        s: (mixed.OUT / p / s, mixed.OUT / p / s / "rank-lock.json") for s in ("library", "supplied")
    }


def originals(panel, folder, seal):
    if panel.startswith("Claim"):
        for uid, h in seal["packets"].items():
            f = folder / (uid + ".json.gz")
            assert study.filehash(f) == h
            r = search.load(f)
            yield (
                r["id"],
                None,
                {
                    f"{arm}/{c}/{var}": v
                    for c, vs in r["cases"].items()
                    for k, v in vs.items()
                    for arm, var in [k.split("-")]
                },
            )
    else:
        for file, h in seal["packets"].items():
            f = folder / file
            assert study.filehash(f) == h
            r = search.load(f)
            yield r["id"], r["allowed"], r["cases"]


def numeric(blk, docs):
    return [[[docs[d] if isinstance(d, str) else d, a, b] for d, a, b in group] for group in blk]


def run(panel):
    out = OUT / panel
    ix, scopes = fixture(panel)
    docs = {v["document"]: i for i, v in enumerate(ix.pages) if "document" in v}
    files = [
        Path(__file__),
        Path(renderer.__file__),
        Path(__file__).with_name("protocol.md"),
        Path(heading_only.__file__),
        Path(search.__file__),
        Path(reader.__file__),
        Path(mixed.__file__),
    ]
    study.write_once(
        out / "freeze.json",
        dict(
            code={str(p.relative_to(study.TRIAL)): study.filehash(p) for p in files},
            scopes={k: study.filehash(v[1]) for k, v in scopes.items()},
            maps=sha(
                search.encoded(
                    [
                        [[a, [[s.start, s.end] for s in part]] for a, part in zip(starts, paths, strict=True)]
                        for starts, paths in ix.sections
                    ]
                )
            ),
            variants=list(renderer.VARIANTS),
        ),
    )
    for mode, (root, seal) in scopes.items():
        dst = out / mode
        hashes = {}
        for n, (uid, grant, old) in enumerate(originals(panel, root, study.read(seal))):
            file = sha(uid)[:24] + ".json.gz"
            f = dst / file
            if not f.exists():
                cases = {}
                for arm in heading_only.BASES:
                    for cap in search.BUDGETS:
                        pre = f"{arm}/{cap}/"
                        ordinary = old[pre + "original"]
                        blocks = numeric(ordinary["blocks"], docs)
                        cross = sum(
                            len(list(renderer.runs(ix, [reader.Span(*v) for v in group]))) > 1 for group in blocks
                        )
                        variants = list(heading_only.VARIANTS) + list(renderer.VARIANTS)
                        rotation = n % len(variants)
                        for var in variants[rotation:] + variants[:rotation]:
                            t = perf_counter()
                            if var in heading_only.VARIANTS:
                                packet = heading_only.package(ix, blocks, cap, var)
                                fallback = False
                            else:
                                packet, fallback = renderer.package(ix, blocks, cap, var)
                            ms = 1000 * (perf_counter() - t)
                            viz = search.visible(ix, packet)
                            assert packet.used <= cap
                            if grant is not None:
                                assert all(ix.pages[group[0][0]]["document"] in grant for group in packet.blocks)
                            if var in heading_only.VARIANTS:
                                prior = old[pre + var]
                                assert prior["sha256"] == viz["sha256"] and numeric(prior["blocks"], docs) == [
                                    list(map(list, blk)) for blk in packet.blocks
                                ]
                            preserved = renderer.retains(packet, blocks)
                            if var == "retainAllBody":
                                assert preserved
                            viz.update(
                                preserved=preserved,
                                fallback=fallback,
                                crossingBlocks=cross,
                                packMs=ms,
                                retrievalMs=(ordinary.get("ms") if "ms" in ordinary else ordinary["oldRetrievalMs"])
                                + (ms if var != "original" else 0),
                            )
                            cases[pre + var] = viz
                search.store(f, dict(id=uid, grant=grant, cases=cases))
            hashes[file] = study.filehash(f)
        study.write_once(dst / "complete.json", dict(freeze=study.filehash(out / "freeze.json"), archives=hashes))
        print(panel, mode, len(hashes), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    run(cli.parse_args().panel)
