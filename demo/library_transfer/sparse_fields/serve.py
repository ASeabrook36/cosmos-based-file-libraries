"""Search an installed learned passage index locally. No document encoder is loaded at query time."""

import argparse
import json
import os
import subprocess
from contextlib import AbstractContextManager
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.rerank.packets import flat_groups

from .field import HERE, MODEL, OUT, PANELS, Sources, SparseIndex, ranked
from .ingest import binary_root


class Tokenizer(AbstractContextManager):
    def __init__(self, assets):
        python = os.environ.get(
            "library_ENCODER_PYTHON", "/private/tmp/fli-threeway-repaired-dec03/encoder/venv/bin/python"
        )
        self.process = subprocess.Popen(
            [python, str(HERE / "query_worker.py"), str(assets / "tokenizer.json"), str(assets / "idf.json")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            self.detail = json.loads(self.process.stdout.readline())
            assert self.detail["ready"] and not self.detail["encoderModules"]
        except BaseException:
            self.process.stdin.close()
            self.process.wait()
            self.process.stdout.close()
            raise

    def encode(self, question):
        self.process.stdin.write(json.dumps(question) + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def __exit__(self, *_):
        self.process.stdin.close()
        rc = self.process.wait()
        self.process.stdout.close()
        if rc:
            raise RuntimeError("Query tokenizer exited unexpectedly")


def verify_source(corpus, packet):
    bound = {r["document"]: r["source_sha256"] for r in packet["sources"]}
    for doc, old in bound.items():
        if study.filehash(corpus / doc) != old:
            raise ValueError("Source revision changed; reinstall before reopening this result")
    return packet


class SparseReader:
    def __init__(self, corpus, index_path, source_lock, index_lock, tokenizer):
        if study.filehash(index_path) != index_lock["fields"]["plain"]["sha256"]:
            raise ValueError("Sparse index revision mismatch")
        self.source = Sources(corpus)
        self.tokenizer = tokenizer
        self.index = SparseIndex.read(index_path)
        if self.source.digests != source_lock["documents"] or self.index.n != len(self.source.flat):
            raise ValueError("Source snapshot mismatch")
        self.docs = np.asarray([u.doc for u in self.source.flat])

    def packet(self, question, document=None, near=True, budget=900):
        if not isinstance(question, str) or not question.strip() or not 48 <= budget <= 6000:
            raise ValueError("Invalid search request")
        if document is not None and document not in self.source.digests:
            raise ValueError("Unknown source document")
        scores = self.index.score(self.tokenizer.encode(question))
        ix = np.arange(len(scores)) if document is None else np.flatnonzero(self.docs == document)
        order = ix[ranked(scores[ix])[:40]]
        packet = self.source._pack(flat_groups(self.source, order, near), budget)
        return verify_source(self.source.corpus, packet)


def installed(panel, tokenizer):
    d = OUT / panel
    return SparseReader(
        study.RECORDS / PANELS[panel] / "corpus",
        binary_root(panel) / "plain.npz",
        study.read(d / "source-lock.json"),
        study.read(d / "installation.json"),
        tokenizer,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    cli.add_argument("question")
    cli.add_argument("--document")
    cli.add_argument("--passages-only", action="store_true")
    cli.add_argument("--budget", type=int, default=900)
    cli.add_argument("--query-assets", type=Path, default=MODEL)
    opt = cli.parse_args()
    with Tokenizer(opt.query_assets) as tok:
        print(
            json.dumps(
                installed(opt.panel, tok).packet(opt.question, opt.document, not opt.passages_only, opt.budget),
                ensure_ascii=False,
                indent=2,
            )
        )
