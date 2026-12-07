"""Time alternate fresh ordinary/sparse query calls, rechecking actual source revisions in both readers."""

import shutil
import tempfile
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.rerank.packets import flat_groups
from demo.library_transfer.sparse_intake import trial

from .field import CACHE, MODEL, OUT, PANELS, ScopedHybrid, ranked
from .serve import Tokenizer, installed, verify_source


def run():
    timings = []
    meta = {}
    with tempfile.TemporaryDirectory() as t:
        assets = Path(t)
        for name in ("tokenizer.json", "idf.json"):
            shutil.copyfile(MODEL / name, assets / name)
        assert not (assets / "model.onnx").exists()
        start = perf_counter()
        with Tokenizer(assets) as tok:
            boot = perf_counter() - start
            for panel in PANELS:
                start = perf_counter()
                sparse = installed(panel, tok)
                load_s = perf_counter() - start
                src = sparse.source
                views = load(OUT / panel / "packets.json.gz")
                questions = study.read(OUT / panel / "questions-and-views.json")
                plain, _ = trial.inputs(src)
                key = {"U1": "u1", "U2": "u2"}.get(panel, panel)
                with DenseEncoder(CACHE / ("depth-" + key + ".sqlite")) as encoder:
                    index = ScopedHybrid(plain, [u.doc for u in src.flat], encoder)
                    try:

                        def ordinary(q, document, near, index=index, encoder=encoder, src=src):
                            v = encoder.encode([q], cache=False)[0]
                            ix, score = index.scores(q, v, document)
                            packet = src._pack(flat_groups(src, ix[ranked(score)[:40]], near), 900)
                            return verify_source(src.corpus, packet)

                        for q in questions:
                            ordinary(q["question"], q["file"], True)
                            sparse.packet(q["question"], q["file"], True)
                        for i, q in enumerate(questions):
                            for j, (scope, doc) in enumerate((("library", None), ("activeFile", q["file"]))):
                                for k, near in enumerate((False, True)):
                                    for rep in range(3):
                                        methods = [("hybrid", ordinary), ("sparse", sparse.packet)]
                                        if (i + j + k + rep) % 2:
                                            methods.reverse()
                                        for name, method in methods:
                                            ts = perf_counter()
                                            v = method(q["question"], doc, near)
                                            ms = (perf_counter() - ts) * 1000
                                            arm = name + ("Near" if near else "")
                                            expected = views[q["arms"][scope][arm]]
                                            assert v == expected, (panel, q["id"], scope, arm)
                                            timings.append(
                                                dict(
                                                    panel=panel,
                                                    id=q["id"],
                                                    scope=scope,
                                                    arm=arm,
                                                    rep=rep,
                                                    ms=ms,
                                                    tokens=v["tokens"],
                                                )
                                            )
                    finally:
                        index.close()
                meta[panel] = dict(
                    libraryReadSeconds=load_s,
                    questions=len(questions),
                    sourceIndexHash=study.filehash(OUT / panel / "installation.json"),
                )
                print(panel, "verified ordinary and encoder-free sparse serving", flush=True)
    dst = OUT / "tokenizer-only-serving.json"
    record = dict(setupSeconds=boot, queryAssets=tok.detail, panels=meta, paired=timings)
    if not dst.exists():
        study.qc.save(dst, record)
    else:
        assert len(study.read(dst)["paired"]) == len(timings)


if __name__ == "__main__":
    run()
