"""Source-only end-to-end verification of both mixed libraries, independent of any study questions."""
from pathlib import Path
from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from . import calculate,tables


def run():
    checks=[]
    for panel in "AB":
        path=tables.OUT/panel/"table"/"sources.json"
        for src in study.read(path):
            # Exercise a real filtered computation using an observed, unrelated identifier/label.
            ci=next((i for i in range(len(src["columns"])) if len({str(r[i]) for r in src["rows"] if r[i] is not None})>1),0)
            literal=next((str(r[ci]) for r in src["rows"] if r[ci] is not None),"")
            expr={"op":"countRows","filters":[{"column":ci,"operator":"eq","value":literal}]}
            text,cert=calculate.execute(src,expr)
            assert cert["ok"] and cert["dataRows"]==len(src["rows"]) and calculate.verify(src,cert)
            assert tokens(text)<=calculate.MAX_VISIBLE
            changed=dict(cert,answer=[])
            assert not calculate.verify(src,changed)
            checks.append(dict(panel=panel,id=src["id"],inputRevision=src["revision"],codeSHA=study.filehash(Path(calculate.__file__)),
                               issued=expr,originalReceipt=cert["id"],coverage=cert["dataRows"],matched=cert["matchedRows"],
                               tokens=tokens(text),display=text))
    out=tables.OUT/"table-tool-verification.json"
    study.write_once(out,dict(rows=checks,format="All 24 authenticated original TSV/SQLite sources; no benchmark questions or gold read."))
    print("Verified",len(checks),"actual original filtered operations.")
if __name__=="__main__":run()
