"""Freeze actual production settings as native answer arms and reuse completed original controls."""

from types import SimpleNamespace

from demo.library_transfer.eval import study

from .sizes import OUT, REGISTRY
from .trial import HERE

PANELS = ("u1", "u2", "scope-b", "scope-c")
NATIVE = ("current500Near", "current425Near")


def freeze(label):
    panel, base = REGISTRY[label]
    stage = "current-size-" + label
    out = study.root_for(stage)
    out.mkdir(exist_ok=True)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return
    parent = study.root_for(base)
    design, controls = study.verify_seal(parent)
    path = OUT / label / "packets.json"
    study_cases = study.read(path)
    shared = (parent / "answers.json").exists() and (parent / "reviews.json").exists()
    names = [*(["flat", "nearby"] if shared else []), *NATIVE]
    raws = []
    for case in study_cases:
        qid = case["id"]
        row = controls[qid]
        assert case["question"] == row["question"]
        arms = {a: row[a] for a in ("flat", "nearby")}
        arms.update(
            {name: case["arms"][selected] for name, selected in zip(NATIVE, ("v500Nearby", "v425Nearby"), strict=True)}
        )
        raws.append(dict(id=qid, question=row["question"], arms=arms))
    raw = out / "reader-packets.json"
    study.write_once(raw, raws)
    filemap = [
        HERE / "size_native.py",
        HERE / "size-native-protocol.md",
        OUT / "lock.json",
        parent / "freeze.json",
        parent / "packets.json",
        raw,
        path,
    ]
    data = SimpleNamespace(
        stage=stage, arms=names, cap=900, reuse_baselines=base if shared else None, packets_file=raw, seal_file=filemap
    )
    study.freeze(data, out, study.ROOT / design["fixture"])
    study.write_once(
        out / "control-link.json",
        dict(
            panel=panel,
            stage=base,
            arms=["flat", "nearby"],
            includedAndReused=shared,
            parentPacketsSHA256=study.filehash(parent / "packets.json"),
            parameterPacketsSHA256=study.filehash(path),
        ),
    )
    print(stage, "frozen", len(raws), "questions", names, "190 controls", base, flush=True)


if __name__ == "__main__":
    for n in PANELS:
        freeze(n)
