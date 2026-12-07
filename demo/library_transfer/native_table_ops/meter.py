"""Archive original quota observations against the custom table-operation trial's real receipt chain."""
import time
from pathlib import Path
from demo.library_transfer.eval import study
from . import prepare,report


def capture():
    out=prepare.OUT
    answers=study.read(out/"answers.json");grades=study.read(out/"final-grades.json")
    assert grades["answersSHA256"]==study.filehash(out/"answers.json")
    assert answers["planning"]==study.filehash(out/"native-plans.json")
    assert answers["seal"]==study.filehash(out/"answer-lock.json")
    assert len(answers["cases"])==len(grades["rows"])==384
    assert all(study.filehash(out/name)==sha for name,sha in answers["cases"].items())
    root=Path("/private/tmp")/f"fli-library-transfer-{out.name}-20261206"
    observations=[]
    for p in sorted((root/"meter").glob("*.json")):
        d=study.read(p);pct=[w["usedPercent"] for w in (d["primary"],d["secondary"]) if w]
        assert d["limitId"]=="codex" and not d["spendControlReached"] and pct and max(pct)<90
        observations.append(dict(timeNs=int(p.stem),sha256=study.filehash(p),**d))
    receipts=list((out/"sessions").rglob("receipt.json"))
    accepted=sum(len(study.read(f)["attempts"]) for f in receipts)
    extra=sum(v.get("attempts",0) for v in report.archived(out).values())
    local=len(study.read(out/"local-start-archive.json")["attempts"]) if (out/"local-start-archive.json").exists() else 0
    assert len(observations)>=accepted+extra+local
    study.write_once(out/"quota-guard.json",dict(cutoffPercent=90,guardObservations=len(observations),
                     successfulNativeReceipts=len(receipts),acceptedAttempts=accepted,archivedAttempts=extra,
                     preProviderLocalAttempts=local,first=observations[0],last=observations[-1],observations=observations,
                     sourceGradeChain=study.filehash(out/"final-grades.json"),implementation=study.filehash(Path(__file__))))
    print("Verified physical native observations",len(observations),"and attempts",accepted+extra+local,flush=True)


if __name__=="__main__":
    while not (prepare.OUT/"final-grades.json").exists():time.sleep(15)
    capture()
