"""Record a correctly declined typed comparison instead of losing the entire frozen release job."""

from collections import Counter
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.verified_table_ops import operation

from . import stress


def run():
    lock=study.read(stress.OUT/"selection.json")
    assert lock["source"]==study.filehash(Path(stress.__file__))
    study.write_once(stress.OUT/"runtime-adapter.json",dict(frozen=lock["source"],adapter=study.filehash(Path(__file__)),
        reason="The frozen streaming evaluator propagated the existing typed matcher's incomparable predicate exception. Retain all cases, record this as a failed primary operation, and separately display a sensitivity treating incomparable inputs as nonmatches. No input or original reference value is changed."))
    original=stress.run_one
    def safe(meta,q,card):
        try:return original(meta,q,card)
        except ValueError as exc:
            if str(exc)!="incomparable predicate":raise
        failures=Counter();matcher=operation.matches
        def ignore_missing(v,f):
            try:return matcher(v,f)
            except ValueError as e:
                if str(e)!="incomparable predicate":raise
                failures[str(v)]+=1
                return False
        with patch.object(operation,"matches",ignore_missing):
            sensitivity=original(meta,q,card)
        assert failures
        return dict(id=q["id"],db=q["db"],table=q["table"],sourceRows=meta["rows"],sqlValue=sensitivity["sqlValue"],full=None,fullCorrect=False,
                    fullTokens=0,hist=None,reason="incomparable predicate in original cells",histCorrect=False,histMs=0,fullMs=0,
                    views={str(cap):dict(value=None,correct=False,complete=False,supported=False,tokens=0,originalRowsShown=0) for cap in (900,5000)},
                    incomparableValues=dict(failures),rowidSHA=sensitivity["rowidSHA"],predicateStreamSHA=sensitivity["predicateStreamSHA"],
                    permissiveSensitivity=sensitivity)
    with patch.object(stress,"run_one",safe):stress.run()


if __name__=="__main__":run()
