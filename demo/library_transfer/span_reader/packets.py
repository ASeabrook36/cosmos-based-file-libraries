"""Select original evidence around locally detected answer anchors from a common wide-passage shortlist."""

import argparse
import json
import os
import subprocess
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.allocator.engine import compact_locations
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.scoped.reader import ScopedLibrary


class Extractive:
    def __init__(self):
        folder = os.environ.get("library_SPAN_MODEL", "/private/tmp/library-public-bench/local-qa-model")
        exe = os.environ.get(
            "library_ENCODER_PYTHON", "/private/tmp/fli-threeway-repaired-dec03/encoder/venv/bin/python"
        )
        self.worker = subprocess.Popen(
            [exe, str(Path(__file__).with_name("worker.py")), folder],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    def predict(self, q, windows):
        self.worker.stdin.write(json.dumps({"q": q, "windows": windows}) + "\n")
        self.worker.stdin.flush()
        rec = self.worker.stdout.readline()
        if not rec:
            raise RuntimeError("Local span reader stopped")
        return json.loads(rec)

    def close(self):
        self.worker.stdin.close()
        self.worker.wait(timeout=15)
        self.worker.stdout.close()


class Reader:
    def __init__(self, e):
        self.e = e
        self.raw = RawReader(e)
        self.owners = defaultdict(list)
        for i, u in enumerate(e.units):
            for k in u.keys:
                self.owners[k].append(i)

    def packet(self, q, extract):
        e = self.e
        begin = time.perf_counter()
        v = e.encoder.encode([q], cache=False)[0]
        scores = self.raw.wide_index.scores(q, v)
        wide = [self.raw.wide[i] for i in np.argsort(-scores, kind="stable")[:8]]
        texts = []
        locs = []
        for w in wide:
            parts = []
            ranges = []
            offset = 0
            for k in w.keys:
                text = e.atoms[k].text
                parts.append(text)
                ranges.append((k, offset, offset + len(text)))
                offset += len(text) + 1
            texts.append("\n".join(parts))
            locs.append(ranges)
        before = time.perf_counter()
        hits = extract.predict(q, texts)
        finish = time.perf_counter()
        found = {}
        for win, lo, hi, score in hits:
            keys = tuple(k for k, a, b in locs[win] if a < hi and b > lo)
            if not keys:
                continue
            # Collapse repeated matches in overlapping raw windows while preserving shortlist priority.
            value = score - 0.28 * win
            if value > found.get(keys, -1e9):
                found[keys] = value
        rawgroups = [list(w.keys) for w in wide]
        if not found:
            found = {tuple(wide[0].keys[:1]): 0}
        physical = []
        logical = []
        for keys in sorted(found, key=found.get, reverse=True):
            anchor = e.atoms[keys[0]]
            bounds = e.by_doc[anchor.doc]
            near = list(keys)
            size = sum(tokens(e.atoms[k].text) for k in keys)
            for d in range(1, 7):
                for side in (keys[0] - d, keys[-1] + d):
                    if bounds[0] <= side <= bounds[-1] and size + tokens(e.atoms[side].text) <= 155:
                        near.append(side)
                        size += tokens(e.atoms[side].text)
            physical.append(sorted(set(near)))
            ids = list(dict.fromkeys(i for k in keys for i in self.owners[k]))
            bodies = list(dict.fromkeys(k for i in ids for k in e.units[i].keys)) or list(keys)
            body = list(keys)
            size = sum(tokens(e.atoms[k].text) for k in keys)
            for k in sorted(set(bodies) - set(keys), key=lambda k: min(abs(k - j) for j in keys)):
                if size + tokens(e.atoms[k].text) <= 155:
                    body.append(k)
                    size += tokens(e.atoms[k].text)
            head = e.sections[anchor.doc, anchor.section][0]
            prefix = [head] if e.atoms[head].head else []
            deps = [e.dependencies[k] for k in body if k in e.dependencies]
            logical.append(list(dict.fromkeys([*prefix, *deps, *sorted(body)])))
        _, direct = e._direct(q, v)
        first = list(e.flat[direct[0]].keys)
        result = {}
        for prefix, groups in [("spanNear", physical), ("spanSection", logical), ("spanProtected", [first, *logical])]:
            for cap in (660, 900):
                packet = compact_locations(e._pack([*groups, *rawgroups], cap), e.lines)
                result[prefix + str(cap)] = {
                    **packet,
                    "retrievalMs": (time.perf_counter() - begin) * 1000,
                    "spanInferenceMs": (finish - before) * 1000,
                }
        return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("fixture", "questions", "out"):
        cli.add_argument("--" + k, type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    a = cli.parse_args()
    meta = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder(a.cache) as enc:
        lib = ScopedLibrary(a.fixture / "corpus", enc, meta)
        models = {}
        extract = Extractive()
        try:
            output = []
            for q in json.loads(a.questions.read_bytes()):
                if set(q) != {"id", "question"}:
                    raise ValueError("Expected neutral question")
                scope = lib.resolver.resolve(q["question"])
                if scope.document not in models:
                    models[scope.document] = Reader(lib.get_engine(scope.document))
                output.append({**q, "arms": models[scope.document].packet(scope.query, extract)})
            a.out.write_text(json.dumps(output, indent=2) + "\n")
        finally:
            extract.close()
            for m in models.values():
                m.raw.close()
            lib.close()


if __name__ == "__main__":
    main()
