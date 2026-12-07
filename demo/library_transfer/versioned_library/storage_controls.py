"""Repeat exact reuse counts with per-document, count- and size-matched boundary controls."""

from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load

from . import prepare, storage


def displaced(spans):
    lengths = [b - a for a, b in spans]
    mid = len(lengths) // 2
    pos = 0
    for n in lengths[mid:] + lengths[:mid]:
        yield (pos, pos + n)
        pos += n


def fit(text, spans):
    n = len(spans)
    return [(len(text) * i // n, len(text) * (i + 1) // n) for i in range(n)]


def run():
    frozen = study.read(prepare.OUT / "exact-content-reuse.json")["sources"]
    outcome = {}
    for domain in prepare.REVISIONS:
        base = prepare.OUT / domain
        docs = study.read(base / "documents.json")
        materials = [(prepare.raw(domain) / d["path"]).read_bytes().decode() for d in docs]
        groups = {"all": list(range(len(docs)))}
        if domain == "Software":
            groups.update(
                snapshot=[i for i, d in enumerate(docs) if d["kind"] == "docs"],
                changelog=[i for i, d in enumerate(docs) if d["kind"] == "changelog"],
            )
        fixed = [[] for _ in docs]
        for i, a, b in load(base / "coordinates.json.gz")["spans"]:
            fixed[i].append((a, b))
        for kind, ids in groups.items():
            texts = [materials[i] for i in ids]
            c = [(docs[i]["kind"], docs[i]["category"], docs[i]["series"]) for i in ids]
            spans = [list(storage.stable_blocks(t)) for t in texts]
            rotated = [list(displaced(ss)) for ss in spans]
            even = [fit(t, ss) for t, ss in zip(texts, spans, strict=True)]
            for t, ss, rr, ee in zip(texts, spans, rotated, even, strict=True):
                assert len(ss) == len(rr) == len(ee) and sorted(b - a for a, b in ss) == sorted(b - a for a, b in rr)
                assert "".join(t[a:b] for a, b in rr) == "".join(t[a:b] for a, b in ee) == t
            result = {
                k: storage.blocks_stat(texts, c, v, False)
                for k, v in (
                    ("sourceAligned", spans),
                    ("sameLengthsDisplaced", rotated),
                    ("sameCountEven", even),
                    ("ordinary500", [fixed[i] for i in ids]),
                )
            }
            if kind == "all":
                for k in ("ordinary500", "sourceAligned"):
                    assert result[k] == frozen[domain]["methods"][k]["library"]
            outcome[domain + "/" + kind] = result
            print(domain, kind, {k: v["unique"] for k, v in result.items()}, flush=True)
    study.write_once(
        prepare.OUT / "equal-size-content-reuse.json",
        dict(
            code=study.filehash(Path(__file__)),
            original=study.filehash(prepare.OUT / "exact-content-reuse.json"),
            outcomes=outcome,
            limitation="An ingestion-storage comparison. Matching block counts and lengths isolates the effect of "
            "source positions. Source-aligned and alternative boundaries can change answer retrieval.",
        ),
    )


if __name__ == "__main__":
    run()
