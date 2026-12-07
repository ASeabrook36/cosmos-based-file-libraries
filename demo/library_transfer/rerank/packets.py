"""Compare the same local relevance reranker over ordinary windows and source-structured units."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder, Engine

TOP = 24


class Reranker:
    def __init__(self):
        assets = os.environ.get("library_RERANK_DIR", "/private/tmp/library-public-bench")
        python = os.environ.get(
            "library_ENCODER_PYTHON", "/private/tmp/fli-threeway-repaired-dec03/encoder/venv/bin/python"
        )
        self.proc = subprocess.Popen(
            [python, str(Path(__file__).with_name("worker.py")), assets],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    def scores(self, question, texts):
        self.proc.stdin.write(json.dumps([question, texts]) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=15)
        self.proc.stdout.close()


def structure_groups(engine, order):
    groups = []
    for i in order:
        u = engine.units[i]
        header = sorted({engine.dependencies[k] for k in u.keys if k in engine.dependencies})
        first = engine.sections[u.doc, u.section][0]
        label = [first] if len(groups) < 2 and engine.atoms[first].head else []
        groups.append(label + header + list(u.keys))
    return groups


def flat_groups(engine, order, neighbors):
    groups = []
    for i in order:
        u = engine.flat[i]
        keys = list(u.keys)
        if neighbors:
            doc_keys = engine.by_doc[u.doc]
            keys = list(range(max(doc_keys[0], keys[0] - 2), min(doc_keys[-1], keys[-1] + 2) + 1))
        groups.append(keys)
    return groups


def retrieve(engine, reranker, question, arm, budget):
    start = time.perf_counter()
    vec = engine.encoder.encode([question], cache=False)[0]
    t1 = time.perf_counter()
    raw, rank = engine._direct(question, vec)
    if arm == "structure":
        direct_keys = {k for j in rank[:2] for k in engine.flat[j].keys}
        rank = engine._structured(question, vec, raw)
        # Let the new representation compete with units touched by strong conventional passage hits.
        shortlist = list(map(int, rank[:TOP]))
        for j in rank[TOP:]:
            if any(k in direct_keys for k in engine.units[j].keys):
                shortlist.append(int(j))
                if len(shortlist) >= TOP + 4:
                    break
        texts = [engine._unit_text(engine.units[i]) for i in shortlist]
    else:
        shortlist = list(map(int, rank[:TOP]))
        texts = [engine.label(engine.flat[i].doc) + "\n" + engine.flat[i].text for i in shortlist]
    logits = reranker.scores(question, texts)
    order = [shortlist[i] for i in sorted(range(len(logits)), key=lambda i: -logits[i])]
    groups = structure_groups(engine, order) if arm == "structure" else flat_groups(engine, order, arm == "nearby")
    packet = engine._pack(groups, budget)
    return {**packet, "retrievalMs": (time.perf_counter() - start) * 1000, "queryEmbeddingMs": (t1 - start) * 1000}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("corpus", "questions", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--budget", type=int, default=900)
    a = parser.parse_args()
    with DenseEncoder() as enc:
        eng = Engine(a.corpus, enc)
        reranker = Reranker()
        results = []
        try:
            for i, q in enumerate(json.loads(a.questions.read_bytes())):
                assert set(q) == {"id", "question"}
                arms = ["flat", "nearby", "structure"]
                arms = arms[i % 3 :] + arms[: i % 3]
                results.append(
                    {**q, "arms": {arm: retrieve(eng, reranker, q["question"], arm, a.budget) for arm in arms}}
                )
        finally:
            reranker.close()
            eng.close()
        a.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
