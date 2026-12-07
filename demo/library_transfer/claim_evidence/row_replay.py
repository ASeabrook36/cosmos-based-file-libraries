"""Replay the frozen primary ranks on the two panels before opening either arm's gold."""
import gzip
import json
import time
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder

from . import page, reader, row_identity, search, select

OUT = select.OUT / "row-identity"


def retrieve(panel):
    base, dest = select.OUT / panel, OUT / panel
    root = base / "search"
    policy = study.read(OUT / "protocol-lock.json")
    assert policy["implementation"] == study.filehash(Path(row_identity.__file__))
    assert policy["primaryLocks"][panel] == study.filehash(root / "index-lock.json")
    assert study.read(root / "index-lock.json")["implementation"]["page.py"] == study.filehash(Path(page.__file__))
    complete = study.read(root / "complete.json")
    if (dest / "complete.json").exists():
        locked = study.read(dest / "complete.json")
        assert all(study.filehash(dest / (uid + ".json.gz")) == h for uid, h in locked["packets"].items())
        return
    dest.mkdir(exist_ok=True)
    docs, rowmap = [], []
    cost = 0
    for doc in study.read(base / "library.json"):
        data = gzip.decompress((base / "sources" / (doc["sha256"] + ".json.gz")).read_bytes())
        assert select.digest(data) == doc["sha256"]
        raw = json.loads(data)
        projection = page.build(raw)
        t = perf_counter()
        rowmap.append(row_identity.RowIndex(raw, projection))
        cost += perf_counter() - t
        docs.append(projection)
    hashes, parity = {}, []
    with DenseEncoder(select.DATA / f"feverous-{panel}-vectors.sqlite") as enc:
        ix = reader.Index(docs, enc)
        try:
            for q in study.read(base / "questions.json"):
                uid = q["id"]
                old = root / (uid + ".json.gz")
                assert study.filehash(old) == complete["questions"][uid]
                primary = search.load(old)
                output = dest / (uid + ".json.gz")
                if not output.exists():
                    t = perf_counter()
                    vector = enc.encode([q["claim"]], cache=False)[0]
                    scores = ix.flat[190].scores(q["claim"], vector)
                    ranking = np.argsort(-scores, kind="stable").tolist()
                    candidates = ix.lexical(q["claim"], "governing", ranking)
                    shared_ms = (perf_counter() - t) * 1000
                    cases = {}
                    for cap in search.BUDGETS:
                        unchanged = ix.structured("governing", ranking, candidates, cap)
                        reference = primary["cases"][str(cap)]["governing"]
                        verified = search.visible(ix, unchanged)
                        assert verified["sha256"] == reference["sha256"]
                        assert json.loads(json.dumps(verified["blocks"])) == reference["blocks"]
                        begin = perf_counter()
                        packets, trace = row_identity.row_packets(ix, rowmap, ranking, candidates, cap)
                        matched_ms = (perf_counter() - begin) * 1000
                        views = {name: dict(**search.visible(ix, pkt), retrievalMs=shared_ms + matched_ms)
                                 for name, pkt in packets.items()}
                        if not any(s["reason"] == "matched" for s in trace["seeds"]):
                            assert all(v["sha256"] == verified["sha256"] for v in views.values())
                        cases[str(cap)] = {"views": views, "trace": trace, "baseSHA256": verified["sha256"],
                                           "sharedMs": shared_ms, "pairedRenderMs": matched_ms}
                    search.store(output, {"id": uid, "cases": cases})
                data = search.load(output)
                for cap in search.BUDGETS:
                    expected = primary["cases"][str(cap)]["governing"]["sha256"]
                    assert data["cases"][str(cap)]["baseSHA256"] == expected
                    parity.append(expected)
                hashes[uid] = study.filehash(output)
        finally:
            ix.close()
    study.write_once(dest / "complete.json", {"packets": hashes, "primary": study.filehash(root / "complete.json"),
                     "parity": len(parity), "paritySHA256": select.digest("\n".join(parity)), "secondsRowMap": cost,
                     "documents": len(docs), "extraVectors": 0})
    print(panel, len(hashes), "original queries:", len(parity), "identical primary returns", flush=True)


def main():
    while not all((select.OUT / p / "search/complete.json").exists() for p in "AB"):
        time.sleep(15)
    for p in "AB":
        retrieve(p)


if __name__ == "__main__":
    main()
