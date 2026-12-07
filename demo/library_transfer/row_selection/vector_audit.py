"""Reconcile every complete local MiniLM passage matrix with its exact source-index cardinality."""
import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
from demo.library_transfer.eval import study
from . import passages


def verify():
    assert (passages.OUT/"hybrid-results.json").is_file()
    results=[]
    for lock in sorted((passages.OUT/"indexes").glob("*.json")):
        folder=passages.CACHE/lock.stem; record=study.read(lock)
        vector=folder/"full-vectors.npy"
        a=np.load(vector,mmap_mode="r")
        db=folder/"passages.sqlite"
        with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as cx:
            n=cx.execute("SELECT COUNT(*) FROM bounds").fetchone()[0]
            assert n==cx.execute("SELECT COUNT(*) FROM passage").fetchone()[0]==record["passages"]
        assert a.shape==(n,384) and a.dtype==np.dtype("<f4")
        deviations=[]
        for i in range(0,n,2048):
            v=a[i:i+2048]
            assert np.isfinite(v).all()
            deviations.append(float(np.abs(np.linalg.norm(v,axis=1)-1).max()))
        assert max(deviations,default=0)<1e-5
        with vector.open("rb") as f: sha=hashlib.file_digest(f,"sha256").hexdigest()
        results.append(dict(table=lock.stem,rows=n,columns=384,original=record["originalSHA"],
                            indexLock=study.filehash(lock),bytes=vector.stat().st_size,vectorSHA=sha,
                            maxNormDeviation=max(deviations,default=0)))
    assert len(results)==10
    study.write_once(passages.OUT/"full-vector-audit.json",dict(count=sum(r["rows"] for r in results),sources=results,
                    resultSHA=study.filehash(passages.OUT/"hybrid-results.json")))
    print("Fully checked",len(results),"originals and",sum(r["rows"] for r in results),"vectors.")


if __name__=="__main__":
    verify()
