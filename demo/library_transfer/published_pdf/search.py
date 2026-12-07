"""Retrieve passages or pages in an identified long PDF and record the actual source pages shown."""

import argparse
import gzip
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy.reader import Source, Span, gaps
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from . import prepare

ROOT = prepare.DATA / "mmlong-documents"
CACHE = prepare.DATA / "mmlong-pages"
POPPLER = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/poppler/bin"
ARMS = ("flat900", "flat1900", "near1900", "pageText", "pageImage")


def tool(name):
    return shutil.which(name) or str(POPPLER / name)


def read_pages(name):
    folder = CACHE / study.qc.digest(name.encode())[:16]
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "pages.json.gz"
    pdf = ROOT / name
    if not file.exists():
        rendered = subprocess.run(
            [tool("pdftotext"), "-layout", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, check=True
        ).stdout.decode("utf-8")
        pages = rendered.split("\f")
        if pages and not pages[-1].strip():
            pages.pop()
        info = subprocess.check_output([tool("pdfinfo"), str(pdf)], text=True)
        count = int(next(line.split(":", 1)[1] for line in info.splitlines() if line.startswith("Pages:")))
        assert len(pages) == count, (name, len(pages), count)
        file.write_bytes(
            gzip.compress(
                json.dumps(dict(digest=study.filehash(pdf), pages=pages), ensure_ascii=False).encode(), mtime=0
            )
        )
    saved = json.loads(gzip.decompress(file.read_bytes()))
    assert saved["digest"] == study.filehash(pdf)
    return saved["pages"]


@dataclass(frozen=True)
class Hit:
    page: int
    lo: int
    hi: int


def card(pages, hit):
    return f"[p{hit.page + 1}]\n" + pages[hit.page][hit.lo : hit.hi]


def pack(pages, order, cap):
    cards = []
    seen = {}
    for h in order:
        spans = seen.setdefault(h.page, [])
        for s in gaps(Span(str(h.page), h.lo, h.hi), spans.copy()):
            if not pages[h.page][s.lo : s.hi].strip():
                continue
            a, b = s.lo, s.hi
            prefix = "\n\n".join(cards) + ("\n\n" if cards else "")

            def size(end, before=prefix, page=h.page, start=a):
                return tokens(before + card(pages, Hit(page, start, end)))

            if size(b) > cap:
                lo, hi = a, b
                while lo < hi:
                    m = (lo + hi + 1) // 2
                    if size(m) <= cap:
                        lo = m
                    else:
                        hi = m - 1
                b = lo
            if b > a and pages[h.page][a:b].strip():
                cards.append(card(pages, Hit(h.page, a, b)))
                spans.append((a, b))
        if cap - tokens("\n\n".join(cards)) < 22:
            break
    text = "\n\n".join(cards)
    return dict(
        text=text,
        tokens=tokens(text),
        pages=sorted(k + 1 for k, v in seen.items() if v),
        ranges={str(p + 1): rs for p, rs in seen.items() if rs},
    )


def render(name, page):
    folder = CACHE / study.qc.digest(name.encode())[:16]
    stem = folder / f"page-{page + 1:05d}"
    file = stem.with_suffix(".png")
    if not file.exists():
        subprocess.run(
            [
                tool("pdftoppm"),
                "-f",
                str(page + 1),
                "-l",
                str(page + 1),
                "-scale-to",
                "1056",
                "-singlefile",
                "-png",
                str(ROOT / name),
                str(stem),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=True,
        )
    return dict(
        asset=str(file.relative_to(CACHE)),
        sha256=study.filehash(file),
        bytes=file.stat().st_size,
        physicalPage=page + 1,
    )


def query(pages, units, small, whole, question, encoder):
    start = perf_counter()
    vector = encoder.encode([question], cache=False)[0]
    scores = small.scores(question, vector)
    order = np.argsort(-scores, kind="stable").tolist()
    page_order = np.argsort(-whole.scores(question, vector), kind="stable").tolist()
    rank_ms = 1000 * (perf_counter() - start)
    flat = [units[i] for i in order]
    seed = flat[0]
    near = []
    for i in order:
        near.append(units[i])
        adj = [j for j in (i - 1, i + 1) if 0 <= j < len(units)]
        if adj:
            near.append(units[max(adj, key=lambda j: scores[j])])
    base = pack(pages, flat, 900)
    same_page = Hit(seed.page, 0, len(pages[seed.page]))
    add = pack(pages, [same_page], 1000)
    page_extra = base["text"] + "\n\n" + add["text"] if add["text"] else base["text"]
    texts = {
        "flat900": base,
        "flat1900": pack(pages, flat, 1900),
        "near1900": pack(pages, near, 1900),
        "pageText": dict(
            text=page_extra,
            tokens=tokens(page_extra),
            pages=sorted(set(base["pages"] + add["pages"])),
            ranges=[base["ranges"], add["ranges"]],
        ),
        "pageImage": base,
    }
    for value in texts.values():
        assert value["tokens"] <= 1902
    meta = dict(
        firstPage=seed.page + 1,
        rankedMatchPages=list(dict.fromkeys(z.page + 1 for z in flat)),
        directPageOrder=[n + 1 for n in page_order],
        lookupMs=rank_ms,
    )
    return texts, meta


def build(panel):
    master = prepare.select()
    out = prepare.OUT / panel
    seal = prepare.OUT / "selection.json"
    study.write_once(
        out / "search-lock.json",
        dict(
            selection=study.filehash(seal),
            reader=study.filehash(Path(__file__)),
            arms=list(ARMS),
            pdfText="Poppler layout UTF-8, physical page boundaries",
            image=(
                "Physical original page containing best hybrid 500-token passage. Longest side 1,056 pixels. "
                "The same page is used by the same-page text control."
            ),
            unscoped="Source discovery diagnostic to be reported separately from assigned-file reading.",
        ),
    )
    pages_dir = out / "openings"
    pages_dir.mkdir(exist_ok=True)
    with DenseEncoder(CACHE.parent / f"mmlong-vectors-{panel}.sqlite") as encoder:
        for f in master:
            if f["panel"] != panel:
                continue
            name = f["name"]
            dst = pages_dir / (study.qc.digest(name.encode())[:16] + ".json.gz")
            if dst.exists():
                continue
            pages = read_pages(name)
            units = []
            for i, text in enumerate(pages):
                if text.strip():
                    doc = Source(name, text)
                    units.extend(Hit(i, s.lo, s.hi) for s in doc.windows(doc.root, 500))
            if not units:
                units = [Hit(i, 0, len(t)) for i, t in enumerate(pages)]
            stamp = perf_counter()
            small = Hybrid([pages[s.page][s.lo : s.hi] for s in units], encoder)
            whole = Hybrid(pages, encoder)
            index_ms = 1000 * (perf_counter() - stamp)
            rows = []
            try:
                for q in f["questions"]:
                    native = q in f["native"]
                    views, lookup = query(pages, units, small, whole, q, encoder)
                    if not native:
                        for arm in ARMS:
                            views[arm] = {k: v for k, v in views[arm].items() if k in ("tokens", "pages")}
                    image = render(name, lookup["firstPage"] - 1) if native else None
                    rows.append(
                        dict(
                            id=study.qc.digest((name + "\0" + q).encode())[:18],
                            document=name,
                            question=q,
                            genre=f["genre"],
                            native=native,
                            views=views,
                            lookup=lookup,
                            image=image,
                        )
                    )
            finally:
                small.db.close()
                whole.db.close()
            data = dict(
                document=name,
                pdfBlob=f["blob"],
                pdfSHA256=study.filehash(ROOT / name),
                pages=len(pages),
                textTokens=sum(tokens(t) for t in pages),
                blankPages=sum(not t.strip() for t in pages),
                units=len(units),
                indexBuildMs=index_ms,
                rows=rows,
            )
            tmp = dst.with_suffix(".pending")
            tmp.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
            tmp.replace(dst)
            print(panel, name, len(units), len(rows), "complete", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices="AB")
    build(p.parse_args().panel)
