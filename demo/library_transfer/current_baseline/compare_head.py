"""Reproduce the Markdown chunk sequence with the committed file versions without modifying the checkout."""

import asyncio
import hashlib
import importlib.util
import subprocess
import sys
import types

from demo.library_transfer.eval import study

from .trial import PANELS


def read_commit(revision, path):
    return subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=study.ROOT)


def main():
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=study.ROOT, text=True).strip()
    package = "_library_committed_baseline"
    mod = types.ModuleType(package)
    mod.__path__ = []
    sys.modules[package] = mod
    hashes = {}
    for name in ["enums", "extraction", "chunking"]:
        qualified = package + "." + name
        path = "src/fli/" + name + ".py"
        data = read_commit(commit, path)
        hashes[path] = hashlib.sha256(data).hexdigest()
        spec = importlib.util.spec_from_loader(qualified, loader=None)
        module = importlib.util.module_from_spec(spec)
        sys.modules[qualified] = module
        exec(compile(data, commit + ":" + path, "exec"), module.__dict__)
    extraction = sys.modules[package + ".extraction"]
    chunking = sys.modules[package + ".chunking"]
    chunker = chunking.Chunker(chunking.TiktokenTokenizer())
    for name in PANELS:
        root = study.root_for("current-v1-" + name)
        meta, _ = study.verify_seal(root)
        corpus = study.ROOT / meta["fixture"] / "corpus"
        records = study.read(root / "chunk-audit.json")["sourceCharacterReceipts"]
        observed = []
        for f in sorted(corpus.rglob("*.md")):
            doc = f.relative_to(corpus).as_posix()
            sections = asyncio.run(
                extraction.extract(f.read_bytes(), filename=doc, content_type="text/markdown", ocr=None)
            )
            assert sections.outcome == "ok"
            observed.extend((doc, z.index, z.text, z.heading) for z in chunker.chunk(sections.sections))
        assert observed == [(r["document"], r["index"], r["nativeText"], r["heading"]) for r in records]
        study.write_once(
            root / "committed-replay.json",
            dict(
                commit=commit,
                checksums=hashes,
                matchingChunkStrings=len(observed),
                workingSources={p: study.filehash(study.ROOT / p) for p in hashes},
            ),
        )
        print(name, len(observed), commit[:12])


if __name__ == "__main__":
    main()
