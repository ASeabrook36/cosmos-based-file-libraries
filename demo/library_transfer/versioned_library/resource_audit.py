"""Verify version-study provider billing counters, equal-evidence reuse and source-bound timing receipts."""

from collections import defaultdict, Counter
from statistics import mean,median
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf.outcomes import extra
from demo.library_transfer.versioned_library import native,prepare,reader


def run(domain):
    stage=native.stage(domain)
    cfg,p=study.verify_seal(stage)
    answers=study.read(stage/"answers.json")
    signed=study.read(stage/"reviews.json")
    assert signed["answersSHA256"]==study.filehash(stage/"answers.json")
    info={q["id"]:q for q in study.read(prepare.OUT/domain/"strata.json")}
    docs=study.read(prepare.OUT/domain/"documents.json")
    files=[(prepare.raw(domain)/d["path"]).read_bytes().decode() for d in docs]
    views={}
    for i,r in p.items():
        for a in reader.ARMS:
            native.verify_view(r[a],docs,files)
            views[i,a]=r[a]
    physical={}
    groups=defaultdict(list)
    grouped=defaultdict(list)
    for row in answers:
        i,t,a,receipt=row["id"],row["tier"],row["arm"],row["receipt"]
        view=views[i,a]
        key=(i,t,view["text"])
        grouped[key].append(row)
        if receipt not in physical:
            path=stage/"sessions"/receipt/"receipt.json"
            if row["failed"]:
                assert (stage/"terminal-exclusions"/(receipt+".json")).is_file()
                record={"attempts":[]}
            else:
                record=study.read(path)
                assert record["usage"]==row["usage"] and record["inputSHA256"]==row["promptSHA256"]
                assert sum(r["elapsedMs"] for r in record["attempts"])==row["elapsedMs"]
            surcharge,rejected=extra(stage,receipt)
            usage=Counter(row["usage"]);usage.update(surcharge)
            physical[receipt]=dict(totalTokens=usage.get("input_tokens",0)+usage.get("output_tokens",0),
                                   input=usage.get("input_tokens",0),output=usage.get("output_tokens",0),
                                   cached=usage.get("cached_input_tokens",0),
                                   seconds=row["elapsedMs"]/1000 if row["elapsedMs"] is not None else None,
                                   attempts=len(record["attempts"]),rejected=rejected)
        for cohort in ("all",t,info[i]["category"]):
            groups[cohort,a].append(dict(**physical[receipt],sourceTokens=view["tokens"],id=i))
    assert len(grouped)==len(physical)
    assert all(len({(r["receipt"],r["answer"],r["promptSHA256"]) for r in v})==1 for v in grouped.values())
    metrics={}
    for (c,a), rows in groups.items():
        times=[r["seconds"] for r in rows if r["seconds"] is not None]
        metrics.setdefault(c,{})[a]=dict(
            n=len(rows),meanShownTokens=mean(r["sourceTokens"] for r in rows),
            totalProviderMean=mean(r["totalTokens"] for r in rows),
            meanCached=mean(r["cached"] for r in rows),p50Seconds=median(times) if times else None,
            p95Seconds=float(np.quantile(times,.95)) if times else None,unanswered=sum(r["seconds"] is None for r in rows),
        )
    guards=[]
    private=Path("/private/tmp")/f"fli-library-transfer-{stage.name}-20261206"
    for f in sorted((private/"meter").glob("*.json")):
        meter=study.read(f)
        use=[m["usedPercent"] for m in (meter["primary"],meter["secondary"]) if m]
        assert meter["limitId"]=="codex" and not meter["spendControlReached"] and max(use)<cfg["quotaGuardPercent"]==90
        guards.append(dict(timestampNs=int(f.stem),checksum=study.filehash(f),**meter))
    sessions=list((stage/"sessions").rglob("receipt.json"))
    observed=sum(len(study.read(f)["attempts"]) for f in sessions)
    assert len(guards)>=observed>0
    res=dict(
        nativeHash=study.filehash(Path(native.__file__)),input={p:study.filehash(stage/p) for p in
            ("answers.json","reviews.json","freeze.json","design.json")}, allOriginalViewsVerified=len(views),
        logicalAnswers=len(answers),uniquePhysicalAnswers=len(physical),logicalReviews=len(signed["rows"]),
        uniqueGradingCards=signed["uniqueCases"],adjudicatedCards=signed["adjudicatedCases"],
        physicalGradeSessions=len(signed["reviews"]),acceptedPhysicalAttempts=observed,
        chargedExclusions=sum(r["rejected"] for r in physical.values()),quotaObservations=guards,metrics=metrics,
        caveat="Logical cells with byte-identical physical evidence and model share the same physical turn and time. "
               "Mean model tokens include tool-protocol rejection charges. Successful answer times include logged "
               "in-command retries and exclude queue, offline search and evaluation. Account usage is shared.",
    )
    study.write_once(stage/"independent-resource-audit.json",res)
    print(domain,len(physical),observed,len(guards),"first/last",guards[0]["primary"]["usedPercent"],
          guards[-1]["primary"]["usedPercent"],flush=True)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("domain",choices=prepare.REVISIONS)
    run(p.parse_args().domain)
