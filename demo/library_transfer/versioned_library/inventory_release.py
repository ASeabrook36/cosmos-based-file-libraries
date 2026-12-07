"""Compare complete deposited legal inventories with the separately released answer strings."""

from collections import Counter,defaultdict
import re
import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import inventory_scope as audit,prepare

DIGITS=dict(zip("zero one two three four five six seven eight nine ten eleven twelve".split(),range(13)))


def requested(q, dates):
    if not dates: return None
    if q.startswith("How many"): return len(dates)
    if q.startswith("List "): return dates
    if "oldest version" in q: return dates[0]
    if "latest version" in q: return dates[-1]
    raise AssertionError(q)


def annotation(q,answer):
    dates=sorted(set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b",answer)))
    if q.startswith("How many"):
        m=re.search(r"\b(\d+|"+"|".join(DIGITS)+r")\s+versions?\b",answer.lower())
        if not m: return None
        return DIGITS[m[1]] if m[1] in DIGITS else int(m[1])
    if q.startswith("List "):
        return dates or None
    return dates[0] if len(dates)==1 else None


def run():
    cases=study.read(audit.OUT/"questions.json")
    checked=study.read(audit.OUT/"results.json")
    path=prepare.DATA/"Legal/evaluation/evaluation_set.parquet"
    labels=defaultdict(set)
    for r in pq.read_table(path).to_pylist():
        if r["type"]=="Version Listing & Inquiry": labels[r["question"]].add(r["answer"])
    summary=defaultdict(Counter); records=[]
    for c in cases:
        q=c["question"]; i=c["id"]
        raw=sorted(labels[q]); assert raw
        parsed=[annotation(q,a) for a in raw]
        answers={str(v) for v in parsed if v is not None}
        decision={}
        for arm, v in checked["rows"][i].items():
            value=requested(q,v["dates"])
            if len(answers)!=1 or any(a is None for a in parsed):status="ambiguous or unparsed published answer"
            elif value is None:status="no inventory"
            elif str(value) in answers:status="matches published answer"
            else:status="different from published answer"
            summary[arm][status]+=1
            decision[arm]=dict(value=value,status=status)
        records.append(dict(id=i,releaseAnswers=raw,parsed=parsed,arms=decision))
    study.write_once(audit.OUT/"reference-comparison.json",dict(
        questionSelection=study.filehash(audit.OUT/"lock.json"),sourceResults=study.filehash(audit.OUT/"results.json"),
        releaseHash=study.filehash(path),counts={k:dict(v) for k,v in summary.items()},rows=records))
    print(dict(summary))


if __name__=="__main__":
    run()
