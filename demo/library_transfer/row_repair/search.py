"""Seal the query-blind repair; search both original libraries without access to evaluator claims."""

import argparse
import gzip
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.claim_evidence import page, reader, row_identity, search, select
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.row_repair import reader as repair

OUT = study.root_for("row-repair-confirm")
ARMS = ("flat190", "near190", "flat425", "near425", "governing", "rowIdentity", "intactRow")
CAPS = (160, 900)


def freeze():
    OUT.mkdir(exist_ok=True)
    here = Path(__file__).parent
    included = [here/"protocol.md", here/"reader.py", here/"search.py", *map(Path, (
        page.__file__, reader.__file__, row_identity.__file__, search.__file__,
    )), study.TRIAL/"reader/engine.py", study.TRIAL/"reader/dense.py", study.TRIAL/"paper_tree/nodes.py"]
    study.write_once(OUT/"reader-lock.json", dict(
        algorithms={str(p.relative_to(study.TRIAL)):study.filehash(p) for p in included},
        methods=ARMS, budgets=CAPS,
    ))


def run(panel):
    freeze()
    base = OUT / panel
    folder = base / "repair-search"
    folder.mkdir(exist_ok=True)
    if (folder / "complete.json").exists():
        receipt = study.read(folder/"complete.json")
        assert all(study.filehash(folder/(name+".json.gz")) == h for name,h in receipt["questions"].items())
        return
    lock = study.read(OUT/"libraries-lock.json")["panels"][panel]
    assert study.filehash(base/"library.json") == lock["library"]
    pages, previous, guides, address_map = [], [], [], []
    start = perf_counter()
    parse_time = map_time = 0
    for meta in study.read(base/"library.json"):
        data = gzip.decompress((base/"sources"/(meta["sha256"]+".json.gz")).read_bytes())
        assert select.digest(data) == meta["sha256"]
        raw = json.loads(data)
        t = perf_counter()
        projected = page.build(raw)
        parse_time += perf_counter()-t
        pages.append(projected)
        previous.append(row_identity.RowIndex(raw, projected))
        t = perf_counter()
        guide = repair.Addresses(raw, projected)
        map_time += perf_counter()-t
        guides.append(guide)
        row_numbers = {r:n for n,r in enumerate(guide.rows)}
        address_map.append({"rows":[asdict(r) for r in guide.rows],
                            "cells":{k:row_numbers[v] for k,v in guide.cells.items()}})
    storage = len(gzip.compress(search.encoded(address_map), compresslevel=5,mtime=0))
    available = sorted({search.element_id(p,k) for p in pages for k,v in p["elements"].items() if v["start"]<v["end"]})
    search.store(folder/"available.json.gz",available)
    with DenseEncoder(select.DATA / f"feverous-rowrepair-{panel}-vectors.sqlite") as enc:
        t = perf_counter()
        ix = reader.Index(pages,enc)
        index_time = perf_counter()-t
        try:
            hashes = {}
            for q in study.read(base/"questions.json"):
                uid, query = q["id"], q["claim"]
                dest = folder/(uid+".json.gz")
                if not dest.exists():
                    t = perf_counter()
                    vec = enc.encode([query], cache=False)[0]
                    vector_ms = (perf_counter()-t)*1000
                    orders, times = {}, {}
                    for width, hybrid in ix.flat.items():
                        t = perf_counter()
                        scores = hybrid.scores(query,vec)
                        rank = np.argsort(-scores,kind="stable").tolist()
                        orders["flat"+str(width)] = rank
                        times["flat"+str(width)] = (perf_counter()-t)*1000
                        t = perf_counter()
                        orders["near"+str(width)] = ix.near(width,rank,scores)
                        times["near"+str(width)] = times["flat"+str(width)]+(perf_counter()-t)*1000
                    t = perf_counter()
                    candidates = ix.lexical(query,"governing",orders["flat190"])
                    structural = times["flat190"]+(perf_counter()-t)*1000
                    cases = {}
                    for cap in CAPS:
                        views, actual, measured = {}, {}, {}
                        for arm, order in orders.items():
                            width = int(arm[-3:])
                            t = perf_counter()
                            pkt = reader.Packet(pages)
                            ix.fill(pkt,width,order,cap)
                            ms = vector_ms+times[arm]+(perf_counter()-t)*1000
                            views[arm]=dict(**search.visible(ix,pkt), retrievalMs=ms)
                            actual[arm], measured[arm] = pkt, ms
                        t = perf_counter()
                        gov = ix.structured("governing",orders["flat190"],candidates,cap)
                        ms = vector_ms+structural+(perf_counter()-t)*1000
                        views["governing"]=dict(**search.visible(ix,gov),retrievalMs=ms)
                        t = perf_counter()
                        prior,_ = row_identity.row_packets(ix, previous,orders["flat190"],candidates,cap)
                        ms = vector_ms+structural+(perf_counter()-t)*1000
                        views["rowIdentity"]=dict(**search.visible(ix,prior["rowIdentity"]),retrievalMs=ms)
                        t = perf_counter()
                        packet,trace=repair.repaired(ix,guides,query,candidates,orders["flat425"],orders["near425"],
                                                   actual["near425"],cap)
                        ms = measured["near425"]+structural+(perf_counter()-t)*1000
                        views["intactRow"]=dict(**search.visible(ix,packet), retrievalMs=ms)
                        if trace["reason"] != "added intact row":
                            assert views["near425"]["sha256"] == views["intactRow"]["sha256"]
                        else:
                            assert repair.contains(packet.blocks[0],trace["doc"],trace["fields"])
                            assert repair.contains(packet.blocks[0],trace["doc"],trace["header"])
                        cases[str(cap)] = {"views":views,"trace":trace}
                    search.store(dest,dict(id=uid,cases=cases))
                hashes[uid]=study.filehash(dest)
            study.write_once(folder/"complete.json",dict(
                questions=hashes,neutral=study.filehash(base/"questions.json"),library=study.filehash(base/"library.json"),
                reader=study.filehash(OUT/"reader-lock.json"),available=study.filehash(folder/"available.json.gz"),
                storage=ix.storage,sourceFiles=len(pages),sourceParseSeconds=parse_time,indexSeconds=index_time,
                rowAddressSeconds=map_time,rowAddressCompressedBytes=storage,supportedRows=sum(len(g.rows) for g in guides),
                indexedBodyCells=sum(len(g.cells) for g in guides),rejectedDataRows=sum(g.rejected for g in guides),
                filesWithEligibleRows=sum(bool(g.rows) for g in guides),extraRowVectors=0,totalSeconds=perf_counter()-start,
            ))
            print(panel,len(hashes),"complete",flush=True)
        finally:
            ix.close()


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["freeze","A","B"])
    a=p.parse_args()
    freeze() if a.panel=="freeze" else run(a.panel)
