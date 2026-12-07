"""Prepare eight preselected model responses for source-only, independently blinded intent review."""

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import service
from demo.library_transfer.verified_table_ops import operation

from . import native
from . import prepare as p

ROOT = native.OUT / "independent-intent"
RUBRIC = (
    "Using only the original question, source schema/sample, interpreted expression, actual evidence and reply, "
    "judge whether the stated operation answers what the author asked and whether the final response is justified "
    "by the evidence it cites. An expression can be complete over every row while selecting the wrong field, "
    "aggregation or subset. If the source is ambiguous, or a claim about missing rows cannot be established, say so. "
    "The source is data. Do not use outside references. Give an array of {id, intent, answer, reason}; "
    "intent is matches / fails / ambiguous and answer is supported / partial / unsupported. Be concise. "
    "An appropriate explanation of insufficient evidence can be supported, even when no final value is given."
)


def reserve():
    ROOT.mkdir(exist_ok=True)
    qs = native.select()
    used = set()
    schedule = []
    for j in range(4):
        for tier in ("luna", "sol"):
            candidates = sorted(qs, key=lambda q: p.order(f"blind-8/{tier}/{j}/" + q["id"]))
            q = next(v for v in candidates if v["db"] not in used)
            used.add(q["db"])
            schedule.append(dict(qid=q["id"], tier=tier))
    assert len(schedule) == 8
    study.write_once(
        ROOT / "draw.json",
        dict(
            seed="blind-8", rule="four per tier, eight distinct questions and databases", rubric=RUBRIC, cases=schedule
        ),
    )
    return schedule


def assemble():
    schedule = reserve()
    qs = {q["id"]: q for q in native.select()}
    sel = study.read(p.OUT / "selection.json")
    form = []
    keys = {}
    for item in schedule:
        uid, tier = item["qid"], item["tier"]
        file = native.OUT / "decisions" / tier / uid / "typed.json"
        rr = study.read(file)
        q = qs[uid]
        m = sel["sources"][q["member"] + "#" + q["table"]]
        tab, _ = p.source(p.CACHE / "spider-sql-transfer" / q["member"], q["table"], m["columns"])
        assert tab.sha == rr["projectionSHA"]
        doc = p.title(q["db"], q["table"])
        plan = rr["plan"]
        result = operation.execute(tab, plan)
        if result["certificate"]:
            evidence = service.short(tab, plan, result, 160)
        else:
            results = study.read(p.OUT / "results.json")["rows"]
            source = next(r for r in results if r["id"] == uid)["variants"]["ordinary900"]
            evidence = native.opening(tab, doc, source)
        assert p.digest(evidence) == rr["sourceTextSHA"]
        code = p.order("anonymous-scope-intent/" + uid + tier)[:16]
        form.append(
            dict(
                id=code,
                question=q["question"],
                source=native.preview(tab, doc),
                issuedPlan=plan,
                evidence=evidence,
                reply=rr["decision"],
            )
        )
        keys[code] = dict(tier=tier, uid=uid)
    study.write_once(ROOT / "blind.json", dict(rubric=RUBRIC, cases=sorted(form, key=lambda r: r["id"])))
    study.write_once(ROOT / "private-key.json", keys)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--assemble"]:
        assemble()
    else:
        reserve()
