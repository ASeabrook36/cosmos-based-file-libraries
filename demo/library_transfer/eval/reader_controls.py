"""Historical controls for flat passage size, rank-fusion strength, structural representations and source-unit count."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import numpy as np

from demo.library_transfer.allocator.history import STUDIES, Original
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader import engine as rules
from demo.library_transfer.reader.engine import Hybrid, windows

from . import study


def develop(encoder, folder, sub, name):
    e = Engine(folder / sub, encoder)
    rows = []
    extras = []
    try:
        size_indices = {}
        for size, overlap in ((85, 16), (125, 26), (190, 40), (280, 56), (425, 85)):
            if size == 190:
                size_indices[size] = e.flat, e.flat_index
            else:
                us = [e._unit(ids) for ks in e.by_doc.values() for ids in windows(ks, e.atoms, size, overlap)]
                index = Hybrid([e.label(u.doc) + "\n" + u.text for u in us], encoder)
                extras.append(index)
                size_indices[size] = us, index
        raw_unit = Hybrid([e.label(u.doc) + "\n" + u.text for u in e.units], encoder)
        extras.append(raw_unit)
        originals = {d: Original(lines) for d, lines in e.lines.items()}
        for q in study.read(folder / "gold.json"):
            facts = [
                [(v["document"], originals[v["document"]].matches(v)) for v in fact["evidence"]] for fact in q["facts"]
            ]
            text = q["question"]
            vector = encoder.encode([text], cache=False)[0]

            def add(label, groups, facts=facts, qid=q["id"]):
                visible = e._pack(groups, 900)
                by_doc = defaultdict(list)
                for s in visible["sources"]:
                    by_doc[s["document"]].append(s)
                yes = [all(originals[d].included(matches, by_doc[d]) for d, matches in f) for f in facts]
                rows.append(
                    dict(
                        study=name,
                        id=qid,
                        configuration=label,
                        allRequiredEvidence=all(yes),
                        facts=sum(yes),
                        tokens=visible["tokens"],
                    )
                )

            for size, (us, ix) in size_indices.items():
                rank = np.argsort(-ix.scores(text, vector), kind="stable")
                add("flat-size-" + str(size), [us[i].keys for i in rank])
            for w in (0.35, 0.52, 0.70):
                with patch.object(rules, "LEXICAL_WEIGHT", w):
                    _, fr = e._direct(text, vector)
                    add("flat-bm25-weight-" + str(w), [e.flat[i].keys for i in fr])
            raw, _ = e._direct(text, vector)
            ranked = e._structured(text, vector, raw)
            cases = {
                "raw-fine": np.argsort(-raw_unit.scores(text, vector), kind="stable"),
                "path-header-fine": np.argsort(-e.unit_index.scores(text, vector), kind="stable"),
                "hierarchical": ranked,
                "hierarchical-with-table-headers": ranked,
                "full": ranked,
            }
            for label, ixs in cases.items():
                groups = []
                for pos, i in enumerate(ixs):
                    u = e.units[i]
                    keys = list(u.keys)
                    if label in ("hierarchical-with-table-headers", "full"):
                        keys = sorted({e.dependencies[k] for k in u.keys if k in e.dependencies}) + keys
                    first = e.sections[u.doc, u.section][0]
                    if label == "full" and pos < 2 and e.atoms[first].head:
                        keys = [first] + keys
                    groups.append(keys)
                add(label, groups)
                if label == "full":
                    for depth in (4, 6, 8, 10, 12, 16):
                        add("depth-" + str(depth), groups[:depth])
    finally:
        for i in extras:
            i.db.close()
        e.close()
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    all_rows = []
    hashes = {}
    for name, sub in STUDIES.items():
        folder = study.ROOT / "demo" / name
        with DenseEncoder(args.cache) as encoder:
            all_rows.extend(develop(encoder, folder, sub, name))
        hashes[name] = study.filehash(folder / "gold.json")
    conf = defaultdict(list)
    for r in all_rows:
        conf[r["configuration"]].append(r)
    summary = {
        k: dict(
            questions=len(rs),
            complete=sum(r["allRequiredEvidence"] for r in rs),
            meanTokens=round(mean(r["tokens"] for r in rs), 1),
            perPanel={s: sum(r["allRequiredEvidence"] for r in rs if r["study"] == s) for s in STUDIES},
        )
        for k, rs in conf.items()
    }
    study.write_once(
        args.out,
        dict(
            status="development only; all five source panels predate transfer",
            goldHashes=hashes,
            summary=summary,
            rows=all_rows,
        ),
    )
    print(json.dumps({k: v["complete"] for k, v in summary.items()}))


if __name__ == "__main__":
    main()
