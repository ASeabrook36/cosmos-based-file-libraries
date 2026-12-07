"""Seal and verify the question-blind native workspace parsers, index bytes, and serving policy."""

from pathlib import Path

from demo.library_transfer.eval import study

from .index import CACHE, HERE, INPUTS, OUT, PANELS


def state():
    paths = [HERE / p for p in ("protocol.md", "intake.py", "index.py", "reader.py", "scoped.py", "freeze.py")]
    base = HERE.parent
    paths += [
        base / name
        for name in (
            "claim_evidence/reader.py",
            "mixed_operations/reader.py",
            "reader/engine.py",
            "reader/dense.py",
            "reader/encoder_worker.py",
            "paper_tree/nodes.py",
            "eval/study.py",
        )
    ]
    out = dict(
        files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in paths},
        panels={},
        reservation=study.filehash(INPUTS / "reservation.json"),
    )
    for panel in PANELS:
        directory = CACHE / "local-index-v1" / panel
        lock_path = OUT / panel / "index-lock.json"
        lock = study.read(lock_path)
        src = OUT / panel / "intake"
        manifest = study.read(src / "complete.json")
        assert manifest["parserSHA256"] == study.filehash(HERE / "intake.py")
        assert manifest["inputManifestSHA256"] == lock["rawManifest"] == study.filehash(INPUTS / f"{panel}.json")
        assert lock["protocol"] == study.filehash(HERE / "protocol.md") and lock["indexCode"] == study.filehash(
            HERE / "index.py"
        )
        assert lock["sourceIntake"] == study.filehash(src / "complete.json")
        for r in manifest["files"]:
            assert study.filehash(src / r["filename"]) == r["gzipSHA256"]
            assert study.filehash(CACHE / "input" / panel / r["path"]) == r["revision"]
        for name, digest in lock["files"].items():
            assert Path(name).name == name and study.filehash(directory / name) == digest
        out["panels"][panel] = study.filehash(lock_path)
    return out


def verify():
    saved = study.read(OUT / "freeze.json")
    if saved != state():
        raise ValueError("The frozen build no longer matches its original source and retrieval policy")
    return saved


if __name__ == "__main__":
    study.write_once(OUT / "freeze.json", state())
    print("Verified both question-blind workspace builds", verify()["panels"])
