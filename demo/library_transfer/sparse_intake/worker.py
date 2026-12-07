"""Tokenize queries and produce source-only OpenSearch sparse vectors on the local CPU."""

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

LOCK = {
    "model.onnx": "7a630c8258890503bf62e5ec15acb1a6f4491b057df2ade358436109d75afa0a",
    "idf.json": "da23a1c0b9252776cc8c6d70fd14723e218f484d489cd9027ac6e4065d5b9edd",
    "tokenizer.json": "ea725c60b9022a7a491ffc348b5622a199853c806d625f673d0e2ebf1c3b5312",
}


def main(loc, cache):
    for name, h in LOCK.items():
        with (loc / name).open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == h
    ort.disable_telemetry_events()
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 2
    opt.inter_op_num_threads = 1
    model = ort.InferenceSession(str(loc / "model.onnx"), opt, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(str(loc / "tokenizer.json"))
    tok.no_truncation()
    tok.no_padding()
    vocab = tok.get_vocab()
    idf = {vocab[t]: float(w) for t, w in json.loads((loc / "idf.json").read_bytes()).items() if t in vocab}
    special = {vocab[w] for w in ("[PAD]", "[CLS]", "[SEP]", "[UNK]", "[MASK]")}
    db = sqlite3.connect(cache)
    db.execute("CREATE TABLE IF NOT EXISTS item(k BLOB PRIMARY KEY,ids BLOB,weights BLOB)")
    fingerprint = hashlib.sha256(Path(__file__).read_bytes()).digest()

    def document(s):
        h = hashlib.sha256(fingerprint + s.encode()).digest()
        memo = db.execute("SELECT ids,weights FROM item WHERE k=?", (h,)).fetchone()
        if memo:
            return [np.frombuffer(memo[0], dtype="<u2").tolist(), np.frombuffer(memo[1], dtype="<f4").tolist()]
        textids = tok.encode(s, add_special_tokens=False).ids
        pooled = np.zeros(30522, dtype=np.float32)
        for start in range(0, max(1, len(textids)), 510):
            ids = np.asarray([[101, *textids[start : start + 510], 102]], dtype=np.int64)
            logits = model.run(["logits"], {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0]
            np.maximum(pooled, logits[0].max(axis=0), out=pooled)
        pooled[list(special)] = 0.0
        ids = np.flatnonzero(pooled > 0).astype("<u2")
        weights = np.log1p(np.log1p(pooled[ids])).astype("<f4")
        db.execute("INSERT INTO item VALUES(?,?,?)", (h, ids.tobytes(), weights.tobytes()))
        return [ids.tolist(), weights.tolist()]

    for line in sys.stdin:
        kind, texts = json.loads(line)
        if kind == "document":
            rows = [document(s) for s in texts]
            db.commit()
        elif kind == "query":
            rows = []
            for s in texts:
                ids = sorted(set(tok.encode(s, add_special_tokens=False).ids) - special)
                rows.append([ids, [idf.get(k, 0.0) for k in ids]])
        else:
            raise ValueError(kind)
        print(json.dumps(rows), flush=True)
    db.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
