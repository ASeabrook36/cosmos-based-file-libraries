"""Pinned local ColBERT inference. Index token vectors at intake, score candidate source IDs at search."""

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ASSETS = {
    "colbert.onnx": "de45baeaa7a48cda647fcf71582e2a0920dca303654034570aa6144d84526283",
    "colbert-tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "colbert-config.json": "cf4365f8e080ac3fae2823edae5212e168083d2fef5a7a5e37ee36192c9d6e58",
}


class Encoder:
    def __init__(self, folder):
        for n, sha in ASSETS.items():
            if hashlib.sha256((folder / n).read_bytes()).hexdigest() != sha:
                raise ValueError(n)
        cfg = json.loads((folder / "colbert-config.json").read_bytes())
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        opts.inter_op_num_threads = 1
        ort.disable_telemetry_events()
        self.model = ort.InferenceSession(str(folder / "colbert.onnx"), opts, providers=["CPUExecutionProvider"])
        self.tk = Tokenizer.from_file(str(folder / "colbert-tokenizer.json"))
        self.tk.no_padding()
        self.tk.no_truncation()
        self.skip = {self.tk.token_to_id(w) for w in cfg["skiplist_words"]}
        self.config = cfg
        self.db = {}

    def tokenize(self, s):
        return self.tk.encode(s, add_special_tokens=False).ids

    def sequence(self, record, query):
        prefix, body = record
        if query:
            words = self.tokenize(body)[: self.config["query_length"] - 3]
            ids = [101, self.config["query_prefix_id"], *words, 102]
            return ids, list(range(len(ids)))
        limit = self.config["document_length"] - 3
        front = self.tokenize(prefix)[:55]
        words = self.tokenize(body)[: limit - len(front)]
        ids = [101, self.config["document_prefix_id"], *front, *words, 102]
        keep = [0, 1] + [i for i in range(2 + len(front), len(ids) - 1) if ids[i] not in self.skip] + [len(ids) - 1]
        return ids, keep

    def encode(self, records, query=False):
        seq = [self.sequence(r, query) for r in records]
        order = sorted(range(len(seq)), key=lambda i: len(seq[i][0]))
        out = [None] * len(seq)
        for n in range(0, len(order), 24):
            batch = order[n : n + 24]
            length = max(len(seq[i][0]) for i in batch)
            ids = np.zeros((len(batch), length), np.int64)
            mask = np.zeros_like(ids)
            for j, i in enumerate(batch):
                words, _ = seq[i]
                ids[j, : len(words)] = words
                mask[j, : len(words)] = 1
            hidden = self.model.run(
                ["output"], {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            )[0]
            for j, i in enumerate(batch):
                v = hidden[j, seq[i][1], :]
                v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
                out[i] = v.astype(np.float32 if query else np.float16)
        return out

    def run(self, r):
        name = r["index"]
        if "records" in r:
            start = time.perf_counter()
            v = self.encode(r["records"])
            self.db[name] = v
            return {"units": len(v), "bytes": sum(m.nbytes for m in v), "buildSeconds": time.perf_counter() - start}
        query = self.encode([("", r["query"])], query=True)[0]
        groups = [self.db[name][i] for i in r["candidates"]]
        if not groups:
            return []
        # Concatenate just the candidate shortlist. Normalize at intake. Max over source tokens, mean over query.
        joined = np.concatenate(groups).astype(np.float32)
        sim = query @ joined.T
        starts = np.cumsum([0] + [len(v) for v in groups[:-1]])
        scores = np.maximum.reduceat(sim, starts, axis=1).mean(axis=0)
        return scores.tolist()


if __name__ == "__main__":
    enc = Encoder(Path(sys.argv[1]))
    for line in sys.stdin:
        print(json.dumps(enc.run(json.loads(line))), flush=True)
