"""Freeze neutral QMSum retrieval and original character addresses for every tested reader."""
import argparse
import hashlib
import re
from pathlib import Path
from time import perf_counter

from demo.library_transfer.conversation_source.prepare import EXCLUDE
from demo.library_transfer.eval import study
from demo.library_transfer.meeting.fetch import DOMAINS, REV
from demo.library_transfer.meeting.reader import ARMS, Transcript
from demo.library_transfer.reader import DenseEncoder


def question_id(path, question, occurrence):
    return hashlib.sha256(f"{path}\n{question}\n{occurrence}".encode()).hexdigest()[:20]


def neutral(source, path):
    counts = {}
    for item in source["general_query_list"] + source["specific_query_list"]:
        query = item["query"]
        counts[query] = counts.get(query,0) + 1
        yield question_id(path,query,counts[query]), query


def run(data, out, cache):
    manifest = study.read(data / "manifest.json")
    assert manifest["revision"] == REV and len(manifest["files"]) == 35
    out.mkdir(parents=True,exist_ok=True)
    here = Path(__file__).parent
    study.write_once(out/"lock.json",dict(dataset=manifest["revision"], files=manifest["files"],
                      methods={n:study.filehash(here/n) for n in ("fetch.py","reader.py","run.py","evaluate.py","protocol.md")}))
    with DenseEncoder(cache) as encoder:
        for domain in DOMAINS:
            for spec in manifest["files"]:
                path = spec["path"]
                if path.split("/")[1] != domain:
                    continue
                original = data/path
                assert study.filehash(original) == spec["sha256"]
                target = out/domain/(original.stem+".json")
                if target.is_file():
                    continue
                source = study.read(original)
                start = perf_counter()
                transcript = Transcript(source["meeting_transcripts"],encoder)
                build = perf_counter() - start
                rows = []
                try:
                    for k,q in neutral(source,path):
                        if EXCLUDE.search(q):
                            rows.append(dict(id=k, excluded="operational topic", question=q))
                            continue
                        start=perf_counter()
                        vector=encoder.encode([q],cache=False)[0]
                        embedding=(perf_counter()-start)*1000
                        scores,times={},{}
                        for size,index in transcript.indices.items():
                            start=perf_counter()
                            scores[size]=index.scores(q,vector)
                            times[size]=(perf_counter()-start)*1000
                        packets={}
                        for arm in ARMS:
                            v=transcript.packet(q,vector,scores,arm)
                            size = 425 if arm=="wideNearby" else 190 if arm in ("flat","nearby") else 110
                            v["retrievalMs"]=embedding+times[size]+v["assemblyMs"]
                            packets[arm]=v
                        rows.append(dict(id=k,question=q,arms=packets))
                    study.write_once(target,dict(path=path,documentSHA256=spec["sha256"], buildSeconds=build,
                                     turns=len(source["meeting_transcripts"]), vectors={s:len(ix.vectors) for s,ix in transcript.indices.items()},
                                     parentGroups={k:len(v) for k,v in transcript.parents.items()}, rows=rows))
                finally:
                    transcript.close()
                print(domain, original.stem, len(rows), "questions",flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for v in ("data","out","cache"):
        p.add_argument("--"+v,type=Path,required=True)
    a=p.parse_args()
    run(a.data,a.out,a.cache)
