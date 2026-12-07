"""Encode only the original pixels and question text with the pinned, offline visual retrieval weights."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import sentence_transformers
import torch
import transformers
from PIL import Image
from safetensors import safe_open
from sentence_transformers import MultiVectorEncoder

from .weights import REVISION, ROOT

OUT = Path(__file__).resolve().parents[3] / "records" / "library-transfer-20261206" / "visual-library-search"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, data):
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def vector_path(identifier):
    return ROOT / "embeddings" / (identifier + ".npy")


def bind(weights):
    # The release exposes the trained projection as a Sentence Transformers module.
    # Verify the duplicate projection parameters in its base checkpoint are exactly the ones we use.
    with (
        safe_open(weights / "1_Dense/model.safetensors", framework="pt") as head,
        safe_open(weights / "model.safetensors", framework="pt") as base,
    ):
        for k in head.keys():
            assert torch.equal(head.get_tensor(k), base.get_tensor("custom_text_proj." + k.rsplit(".", 1)[1]))


def run(collection, device):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    torch.set_num_threads(2)
    folder = OUT / collection
    data = read(folder / "ready.json")
    assert all(digest(folder / k) == v for k, v in data.items())
    (ROOT / "embeddings").mkdir(parents=True, exist_ok=True)
    ticks = folder / "encoding"
    ticks.mkdir(exist_ok=True)
    weights = ROOT / "model"
    bind(weights)
    start = perf_counter()
    model = MultiVectorEncoder(
        str(weights),
        device=device,
        local_files_only=True,
        trust_remote_code=False,
        model_kwargs={"attn_implementation": "sdpa"},
    )
    model_load = perf_counter() - start

    def sync():
        if device == "mps":
            torch.mps.synchronize()

    config = dict(
        model=REVISION,
        device=device,
        torch=torch.__version__,
        sentenceTransformers=sentence_transformers.__version__,
        transformers=transformers.__version__,
        implementation=digest(Path(__file__)),
        dtype="float16 storage",
        attention="sdpa",
    )
    lock = ticks / "encoding-lock.json"
    if lock.exists():
        assert read(lock) == config
    else:
        save(lock, config)
    with torch.inference_mode():
        # Write queries first so partial page progress is usable for a hardware check.
        qm = read(folder / "questions.json")
        for kind, rows in (("query", qm), ("page", read(folder / "pages.json"))):
            for n, r in enumerate(rows):
                key = ("q-" if kind == "query" else "p-") + r["id"]
                vpath = vector_path(key)
                receipt = ticks / (key + ".json")
                content = hashlib.sha256(r["question"].encode()).hexdigest() if kind == "query" else r["imageSHA256"]
                if receipt.is_file():
                    prior = read(receipt)
                    assert prior["source"] == content and vpath.is_file() and digest(vpath) == prior["embedding"]
                    continue
                if kind == "page":
                    img = Path(r["image"])
                    assert digest(img) == content
                sync()
                t = perf_counter()
                if kind == "query":
                    v = model.encode_query([r["question"]], show_progress_bar=False)[0]
                else:
                    with Image.open(img) as im:
                        v = model.encode_document([im.convert("RGB")], show_progress_bar=False)[0]
                sync()
                arr = v.detach().float().cpu().numpy()
                elapsed = perf_counter() - t
                assert arr.ndim == 2 and arr.shape[1] == 128 and len(arr) > 0 and np.isfinite(arr).all()
                norms = np.linalg.norm(arr, axis=1)
                assert np.allclose(norms, 1, atol=1e-3), (kind, r["id"], float(norms.min()), float(norms.max()))
                tmp = vpath.with_suffix(".pending")
                with tmp.open("wb") as f:
                    np.save(f, arr.astype(np.float16), allow_pickle=False)
                tmp.replace(vpath)
                save(
                    receipt,
                    dict(
                        id=r["id"],
                        kind=kind,
                        source=content,
                        embedding=digest(vpath),
                        shape=list(arr.shape),
                        storedBytes=vpath.stat().st_size,
                        encodeSeconds=elapsed,
                    ),
                )
                if n == 0 or (n + 1) % 50 == 0:
                    print(collection, kind, n + 1, "/", len(rows), round(elapsed, 3), "s", flush=True)
    proofs = {p.name: digest(p) for p in ticks.glob("*.json") if p != lock}
    assert len(proofs) == len(qm) + len(read(folder / "pages.json"))
    save(folder / "encoding-complete.json", dict(config=digest(lock), records=proofs))
    print(collection, "finished", len(proofs), "records; load", round(model_load, 2), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("collection", choices=("scan", "pdf"))
    cli.add_argument("--device", choices=("mps", "cpu"), default="mps")
    args = cli.parse_args()
    run(args.collection, args.device)
