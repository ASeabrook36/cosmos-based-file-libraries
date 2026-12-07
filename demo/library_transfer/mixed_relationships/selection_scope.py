"""Bind the single-reviewer, retrieval-blind scope judgments to the exact 96 visible questions."""

from collections import Counter

from . import selection_common as c

GROUP = {
    "explicit_anchor": "anchored",
    "descriptive_anchor": "anchored",
    "ambiguous_anchor": "ambiguous",
    "requires_scope": "requires_scope",
}


def freeze():
    tsv = c.OUT / "question-scope-judgments.tsv"
    protocol = c.OUT / "question-scope-protocol.md"
    judgments = {}
    for line in tsv.read_text().splitlines():
        i, tag, why = line.split("\t")
        assert tag in GROUP and i not in judgments and len(why) > 35
        judgments[i] = (tag, why)
    output = []
    summaries = {}
    for p in "AB":
        dest = c.OUT / p
        qs = c.read(dest / "questions.json")
        scope = {r["id"]: r for r in c.read(dest / "scope.json")}
        subgroup = Counter()
        for q in qs:
            i = q["id"]
            tag, why = judgments.pop(i)
            r = scope[i]
            group = GROUP[tag]
            output.append(
                dict(
                    id=i,
                    panel=p,
                    namespace=r["namespace"],
                    cohort=r["cohort"],
                    question=q["question"],
                    questionSHA256=c.digest(q["question"]),
                    tag=tag,
                    stratum=group,
                    reason=why,
                )
            )
            subgroup["all/" + group] += 1
            subgroup[r["namespace"] + "/" + group] += 1
        summaries[p] = dict(subgroup)
    assert not judgments and len(output) == 96
    c.write(
        c.OUT / "question-scope-audit.json",
        dict(
            protocol=c.digest(protocol.read_bytes()),
            judgments=c.digest(tsv.read_bytes()),
            sourceLock=c.digest((c.OUT / "source-lock.json").read_bytes()),
            summary=summaries,
            rows=output,
        ),
    )
    print(Counter(v["stratum"] for v in output), Counter((v["cohort"], v["stratum"]) for v in output))


if __name__ == "__main__":
    freeze()
