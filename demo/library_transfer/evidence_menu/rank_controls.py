"""Ablate note indexing on identical source ranges and match conventional passages to each ranked packet's size."""

import argparse
from collections import defaultdict
from statistics import mean
from unittest.mock import patch

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid

from .reader import MenuReader, batch_open


def build(corpus, catalogue, neutral, original=None):
    assert all(set(q) == {"question", "id"} for q in neutral)
    packets = []
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as encoder:
        e = Engine(corpus, encoder)
        rr = RawReader(e)
        reader = MenuReader(e, study.read(catalogue))
        # Change only the index text. The ranges, labels and conventional passage scores are identical.
        literal = Hybrid(
            [e.label(e.atoms[keys[0]].doc) + "\n" + source for keys, _, _, source, _ in reader.options], encoder
        )
        try:
            for q in neutral:
                prompt = q["question"]
                menu = reader.menu(prompt)
                if original is not None:
                    assert menu["options"] == original[q["id"]]["options"]
                rank = batch_open(menu, [o["id"] for o in menu["options"]], corpus)
                cap = rank["tokens"]
                with patch.object(reader, "index", literal):
                    raw_menu = reader.menu(prompt)
                source_rank = batch_open(raw_menu, [o["id"] for o in raw_menu["options"]], corpus)
                arms = {
                    "ranked_with_notes": rank,
                    "same_ranges_source_index": source_rank,
                    "flat_at_ranked_tokens": e.packet(prompt, "flat", cap),
                    "nearby_at_ranked_tokens": e.packet(prompt, "nearby", cap),
                    "wide_at_ranked_tokens": rr.packet(prompt, "raw425", cap),
                    "multiscale_at_ranked_tokens": rr.packet(prompt, "raw_multiscale", cap),
                }
                for arm, view in arms.items():
                    assert view["tokens"] <= (900 if arm == "same_ranges_source_index" else cap)
                packets.append({**q, "arms": arms})
        finally:
            reader.close()
            literal.db.close()
            rr.close()
            e.close()
    return packets


def run(panel):
    design, _ = study.verify_seal(study.root_for(panel))
    corpus = study.ROOT / design["fixture"] / "corpus"
    out = study.root_for("menu-" + panel)
    sha = study.read(out / "menu-provenance.json")["catalogueSHA256"]
    catalogue = next(p for p in study.RECORDS.glob("*ingest/records.json") if study.filehash(p) == sha)
    original = {r["id"]: r for r in study.read(out / "menus.json")}
    neutral = study.read(study.root_for(panel) / "questions.json")
    packets = build(corpus, catalogue, neutral, original)
    study.write_once(out / "rank-control-packets.json", packets)
    gold = {r["id"]: r for r in study.read(study.ROOT / design["fixture"] / "gold.json")}
    lines = {p.relative_to(corpus).as_posix(): p.read_text().splitlines() for p in corpus.rglob("*.md")}
    per = defaultdict(list)
    for r in packets:
        for arm, v in r["arms"].items():
            exposure = analysis.packet_result(gold[r["id"]], v, lines)["wholeWitnessesExposed"]
            per[arm].append(dict(id=r["id"], tokens=v["tokens"], complete=exposure))
    result = {
        "scope": "Post hoc development. Change only the index text on the identical ingest-defined ranges. "
        "Then give each standard hybrid reader precisely the ranked-with-notes packet's actual token allowance "
        "for this question. Measure source coverage only.",
        "summary": {
            arm: {
                "keyed": sum(r["complete"] is not None for r in rows),
                "complete": sum(bool(r["complete"]) for r in rows),
                "meanTokens": round(mean(r["tokens"] for r in rows), 1),
            }
            for arm, rows in per.items()
        },
        "packetSHA256": study.filehash(out / "rank-control-packets.json"),
        "perQuestion": per,
    }
    study.write_once(out / "rank-control-exposure.json", result)
    print(panel, result["summary"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", nargs="+", choices=("primary", "unscoped"))
    for panel in p.parse_args().panel:
        run(panel)
