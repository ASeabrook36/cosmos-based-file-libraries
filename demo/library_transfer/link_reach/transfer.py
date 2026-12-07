"""Run only the eligible linked openings on independent standalone questions; retain all fallback episodes."""

import argparse
import shutil
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.link_reach.gate import TitleLinkGate
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.title_links.reader import Links


def prepare(name, cache):
    base = study.root_for(name + "-base")
    design, packets = study.verify_seal(base)
    source = study.ROOT / design["fixture"]
    reach = study.RECORDS / "link-reach" / (name + ".json")
    choices = study.read(reach)["choices"]
    assert set(packets) == set(choices)
    eligible = {k for k, x in choices.items() if x["route"] == "linked"}
    stage = "link-eligible-" + name
    out = study.root_for(stage)
    fixture = study.RECORDS / "link-reach" / "eligible" / name
    target = fixture / "corpus"
    for orig in (source / "corpus").rglob("*"):
        if orig.is_file():
            dest = target / orig.relative_to(source / "corpus")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                shutil.copyfile(orig, dest)
            assert study.filehash(dest) == study.filehash(orig)
    study.write_once(fixture / "gold.json", [q for q in study.read(source / "gold.json") if q["id"] in eligible])
    raw = out / "reader-packets.json"
    if not raw.exists():
        with DenseEncoder(cache) as enc:
            e = Engine(target, enc)
            links = Links(e)
            gate = TitleLinkGate(e)
            try:
                rows = []
                for k in sorted(eligible):
                    q = packets[k]["question"]
                    assert gate.applies(q) and choices[k]["explicitScope"] is None
                    assert e.packet(q, "nearby")["text"] == packets[k]["nearby"]["text"]
                    rows.append(dict(id=k, question=q, arms={"linked": links.packet(q, "linked")}))
                study.write_once(raw, rows)
            finally:
                links.close()
                e.close()
    args = argparse.Namespace(
        stage=stage,
        arms=["linked"],
        cap=900,
        packets_file=raw,
        reuse_baselines=None,
        seal_file=[
            reach,
            Path(__file__),
            Path(__file__).with_name("protocol.md"),
            study.TRIAL / "title_links/reader.py",
        ],
    )
    study.freeze(args, out, fixture)


def report():
    pairs = {}
    cluster = {}
    stages = {}
    hashes = {}
    for name in ("u1", "u2"):
        parent = study.root_for(name + "-base")
        active = study.root_for("link-eligible-" + name)
        design, table = study.verify_seal(parent)
        _, subset = study.verify_seal(active)
        reach = study.read(study.RECORDS / "link-reach" / (name + ".json"))["choices"]
        assert {i for i, v in reach.items() if v["route"] == "linked"} == set(subset)
        matches = defaultdict(dict)
        for out in (parent, active):
            v = study.read(out / "reviews.json")
            assert v["answersSHA256"] == study.filehash(out / "answers.json")
            hashes[out.name] = [study.filehash(out / n) for n in ("freeze.json", "answers.json", "reviews.json")]
            for row in v["rows"]:
                matches[row["tier"], row["id"]][row["arm"]] = {**row, "genre": table[row["id"]]["genre"]}
        fixture = study.ROOT / design["fixture"]
        sources = {
            r["id"]: r["sourceDocument"] for r in study.read(fixture / "candidates.json") if "sourceDocument" in r
        }
        for (_tier, k), arms in matches.items():
            cluster[k] = sources[k]
            arms["policy"] = arms[reach[k]["route"]]
        assert len(table) * 2 == len(matches) and not (set(pairs) & set(matches))
        pairs.update(matches)
        stages[name] = {
            a: sum(m[a]["supported"] for m in matches.values()) for a in ("flat", "nearby", "raw425_neighbor", "policy")
        }
    by = {a: sum(m[a]["supported"] for m in pairs.values()) for a in ("flat", "nearby", "raw425_neighbor", "policy")}
    comparisons = {b: paired(pairs, b, "policy", cluster) for b in ("flat", "nearby", "raw425_neighbor")}
    study.write_once(
        study.RECORDS / "link-reach" / "native-standalone.json",
        dict(count=len(pairs), supported=by, panels=stages, comparisons=comparisons, hashes=hashes),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "report"))
    cli.add_argument("--name", choices=("u1", "u2"))
    cli.add_argument("--cache", type=Path)
    a = cli.parse_args()
    if a.action == "prepare":
        prepare(a.name, a.cache)
    else:
        report()
