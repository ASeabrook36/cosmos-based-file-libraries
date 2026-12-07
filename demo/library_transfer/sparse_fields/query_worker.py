"""Sparse query tokenizer. The two startup arguments are the vocabulary tokenizer and its static query weights."""

import hashlib
import json
import sys
from pathlib import Path

from tokenizers import Tokenizer


def main(tokenizer_path, idf_path):
    expected = {
        tokenizer_path: "ea725c60b9022a7a491ffc348b5622a199853c806d625f673d0e2ebf1c3b5312",
        idf_path: "da23a1c0b9252776cc8c6d70fd14723e218f484d489cd9027ac6e4065d5b9edd",
    }
    for path, digest in expected.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    vocab = tokenizer.get_vocab()
    idf = {vocab[k]: float(w) for k, w in json.loads(idf_path.read_bytes()).items() if k in vocab}
    blocked = {vocab[s] for s in ("[PAD]", "[CLS]", "[SEP]", "[UNK]", "[MASK]")}
    print(
        json.dumps(
            {
                "ready": True,
                "weightBytes": sum(p.stat().st_size for p in expected),
                "encoderModules": [m for m in ("onnxruntime", "torch", "transformers") if m in sys.modules],
            }
        ),
        flush=True,
    )
    for line in sys.stdin:
        question = json.loads(line)
        if not isinstance(question, str):
            raise ValueError("Expected a question string")
        ids = sorted(set(tokenizer.encode(question, add_special_tokens=False).ids) - blocked)
        print(json.dumps([ids, [idf.get(k, 0.0) for k in ids]]), flush=True)


if __name__ == "__main__":
    main(*[Path(p) for p in sys.argv[1:]])
