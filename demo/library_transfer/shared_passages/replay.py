"""Reopen all shared-quote receipts against original release bytes, or print a single expandable example."""

import argparse
import hashlib
import re
from collections import Counter
from pathlib import Path
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.versioned_library import materials, prepare

from . import census, compact, trial


def original(index, doc, expected):
    b = (prepare.raw(index) / doc["path"]).read_bytes()
    digest = hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()
    if digest != expected:
        raise ValueError("Original revision bytes do not match the recorded release.")
    return b.decode()


def verify(view, docs, texts, flavor):
    ranges = view["ranges"]
    quoted = {}
    positions = [[] for _ in ranges]
    for group in view["quotes"]:
        n = group["key"]
        assert n not in quoted and n == len(quoted) + 1
        where = group["occurrences"]
        assert len(where) >= 2
        assert list(map(tuple, where)) == sorted(set(map(tuple, where)))
        for j, (i, a, b) in enumerate(where):
            d, lo, hi = ranges[i]
            assert lo <= a < b <= hi
            literal = texts[d][a:b]
            if j == 0:
                quoted[n] = literal
            assert literal == quoted[n]
            positions[i].append((a, b, n, j == 0))
    rendered = []
    restored = []
    for i, (d, lo, hi) in enumerate(ranges):
        assert 0 <= lo < hi <= len(texts[d])
        title = f"[p{d + 1}] {materials.header(docs[d])}\n"
        ordinary = texts[d][lo:hi]
        restored.append(title + ordinary)
        marker = []
        cursor = lo
        for a, b, n, first in sorted(positions[i]):
            assert a >= cursor
            marker.append(texts[d][cursor:a])
            if first:
                marker.extend((f"⟦{n}⟧", texts[d][a:b], f"⟦/{n}⟧"))
            else:
                marker.append(f"⟦={n}⟧")
            cursor = b
        marker.append(texts[d][cursor:hi])
        rendered.append(title + "".join(marker))
    raw = "\n\n".join(restored)
    expected = "\n\n".join(rendered)
    if quoted:
        expected = compact.LEGEND + "\n\n" + expected
    assert prepare.digest(raw) == view["rawSHA256"]
    if flavor != "withoutPointers":
        assert view["text"] == expected
    assert tokens(view["text"]) == view["tokens"] <= trial.CAP and prepare.digest(view["text"]) == view["sha"]
    return raw, len(quoted), sum(map(len, positions))


def run(chosen=None, show=False):
    dest = trial.OUT
    selection = study.read(dest / "selection.json")
    summary = {}
    examples = []
    for domain, selected in selection["panels"].items():
        base = prepare.OUT / domain
        assert prepare.git(prepare.raw(domain), "rev-parse", "HEAD").decode().strip() == prepare.REVISIONS[domain]
        assert study.filehash(base / "documents.json") == selection["hashes"][domain]["documents"]
        docs = study.read(base / "documents.json")
        texts = [original(domain, d, d["blob"]) for d in docs]
        outputs = census.load(dest / domain / "packets.json.gz")
        counts = Counter()
        for q, row in zip(selected, outputs, strict=True):
            assert q["id"] == row["id"] and q["question"] == row["question"]
            v = row["views"]
            raw = {}
            for arm in trial.ARMS:
                raw[arm], groups, occ = verify(v[arm], docs, texts, arm)
                counts[arm + "/checked"] += 1
                counts[arm + "/quoteGroups"] += groups
                counts[arm + "/linkedOccurrences"] += occ
            assert raw["flat"] == raw["compact"] == raw["withoutPointers"]
            if v["compact"]["quotes"]:
                # The removal control retains each source's distinct framing, dropping only the marked copies.
                no_legend = v["compact"]["text"][len(compact.LEGEND) + 2 :]
                deleted = re.sub(r"⟦=[0-9]+⟧", "[…]", no_legend)
                assert re.sub(r"⟦/?[0-9]+⟧", "", deleted) == v["withoutPointers"]["text"]
            else:
                assert v["flat"]["text"] == v["withoutPointers"]["text"]
            assert v["reinvest"]["ranges"][: len(v["flat"]["ranges"])] == v["flat"]["ranges"]
            if chosen == q["id"]:
                assert v["compact"]["quotes"], "The selected example has no repeated quote."
                print(row["question"], "\n", v["flat"]["tokens"], "→", v["compact"]["tokens"], "source tokens")
                for group in v["compact"]["quotes"]:
                    endpoints = []
                    for i, a, b in group["occurrences"]:
                        d = v["compact"]["ranges"][i][0]
                        endpoints.append((docs[d]["path"], docs[d]["version"], a, b))
                    print("Quote", group["key"], "verified original occurrences:", endpoints)
                if show:
                    print(v["compact"]["text"])
                examples.append(q["id"])
        costs = study.read(dest / domain / "costs.json")
        benefit = mean(c["queryOnly"] - c["compact"] for c in costs["rows"])
        summary[domain] = dict(
            originalRevisions=len(docs),
            counts=dict(counts),
            meanLocalMSOfIndexVsOnDemand=benefit,
            estimatedQueriesToRecoverIngestion=round(costs["indexSeconds"] * 1000 / benefit) if benefit > 0 else None,
            sameRenderingAsQueryOnly=sum(c["queryOnlySame"] for c in costs["rows"]),
            sha256=study.filehash(dest / domain / "packets.json.gz"),
        )
    if chosen and not examples:
        raise ValueError("The requested example is absent from this release.")
    study.write_once(
        dest / "original-replay.json",
        dict(
            score=study.filehash(dest / "source-results.json"), auditor=study.filehash(Path(__file__)), domains=summary
        ),
    )
    if not chosen:
        print(
            "Verified revision openings", sum(v["counts"]["flat/checked"] for v in summary.values()) * len(trial.ARMS)
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--example")
    cli.add_argument("--show", action="store_true")
    args = cli.parse_args()
    run(args.example, args.show)
