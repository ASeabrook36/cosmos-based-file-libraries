"""Rerun the sealed reader on independently paraphrased questions without asking an answering model."""

import argparse
import hashlib

from audit import FIXTURE, HERE, OUT, packet_audit, packet_totals, read, save

from fli_demo.governing_passages import GoverningLibrary

PARAPHRASES_SHA256 = "c2c699636c11a7533df58a7339b5c250b660b0467dd81a9c92d57be5567b67a2"


def check(verify):
    path = HERE / "paraphrases.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == PARAPHRASES_SHA256
    q = {item["id"]: item for item in read(FIXTURE / "gold.json")}
    first = {}
    for item in sorted(q.values(), key=lambda v: v["id"]):
        first.setdefault((item["genre"], item["kind"]), item["id"])
    variants = read(path)
    assert {v["id"] for v in variants} == set(first.values())
    primary = {p["id"]: p for p in read(OUT / "packets.json")}
    frozen = [primary[v["id"]] for v in variants]
    alternate_keys = {}
    alternate = []
    lib = GoverningLibrary(FIXTURE / "corpus")
    try:
        for v in variants:
            key = q[v["id"]]
            assert key["question"] != v["question"]
            alternate_keys[v["id"]] = {**key, "question": v["question"]}
            alternate.append({**v, **lib.pair(v["question"])})
    finally:
        lib.close()
    original_rows = packet_audit(frozen, {x["id"]: q[x["id"]] for x in variants})
    variant_rows = packet_audit(alternate, alternate_keys)
    receipts = []
    for a, b, original, variant in zip(original_rows, variant_rows, frozen, alternate, strict=True):
        assert a["id"] == b["id"]
        receipts.append(
            {
                "id": a["id"],
                "sameBase": original["base"] == variant["base"],
                "original": a["completeKey"],
                "paraphrase": b["completeKey"],
                "originalRelations": original["relations"],
                "paraphrasedRelations": variant["relations"],
            }
        )
    result = {"original": packet_totals(original_rows), "paraphrase": packet_totals(variant_rows), "rows": receipts}
    save(OUT / "phrasing-check.json", result, verify)
    print(result["original"], result["paraphrase"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    check(cli.parse_args().verify)
