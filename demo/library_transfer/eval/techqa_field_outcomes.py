"""Score frozen support-field views against official source locations and separate activation from effectiveness."""

import gzip
import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study, techqa_sections, techqa_source, techqa_title_search
from demo.library_transfer.eval import techqa_field_pairs as fields
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens


def overlap(question, source):
    q = re.findall(r"\w+", question.casefold())
    s = re.findall(r"\w+", source.casefold())
    n = SequenceMatcher(None, q, s, autojunk=False).find_longest_match().size
    return dict(
        longestSharedConsecutiveWords=n,
        sourceWords=len(s),
        questionWords=len(q),
        questionWordSetCoverage=len(set(q) & set(s)) / max(1, len(set(q))),
        sharedRunFractionOfQuestion=n / max(1, len(q)),
    )


def fits(text, top, solution):
    first = reader.Span(*top)
    low = min(w[0] for w in solution)
    high = max(w[1] for w in solution)
    mark = reader.Span(first.doc, low, high)
    combined = [text.card(first)]
    for part in reader.gaps(mark, [(first.lo, first.hi)]):
        combined.append(text.card(part))
    return dict(
        minimalMarkedCardTokens=tokens(text.card(mark)), hitAndMinimalMarkedCardTokens=tokens("\n\n".join(combined))
    )


def score():
    panels = {p: study.read(fields.OUT / p / "opening-lock.json") for p in "AB"}
    rows = []
    reach = []
    joined = []
    for panel in "AB":
        d = fields.OUT / panel
        source = techqa_source.OUT / panel
        assert study.filehash(d / "openings.json.gz") == panels[panel]["sha256"]
        views = json.loads(gzip.decompress((d / "openings.json.gz").read_bytes()))
        q = {r["id"]: r for r in study.read(source / "questions.json")}
        proofs = {r["id"]: r for r in study.read(source / "proof.json")}
        meta = study.read(source / "files.json")
        docs = {k: reader.Source(k, (source / "corpus" / k).read_bytes().decode()) for k in meta}
        inventory = study.read(d / "inventory.json")
        counts = {k["document"]: k for k in inventory["files"]}
        baseline = study.read(techqa_title_search.OUT / f"techqa-{panel}.json")
        sealed = {(r["id"], r["arm"]): r for r in baseline["rows"] if r["title"]}
        pairs_by_document = defaultdict(list)
        for rel in inventory["pairs"]:
            pairs_by_document[rel["source"][0]].append(rel)
        reach.append(
            dict(
                panel=panel,
                files=len(counts),
                filesWithRelation=sum(v["availableTargets"] > 0 for v in counts.values()),
                sourceRelations=len(inventory["pairs"]),
                distinctDestinations=sum(v["uniqueDestinations"] for v in counts.values()),
                targetNotesWithRelation=sum(counts[z["sourceDocument"]]["availableTargets"] > 0 for z in q.values()),
                activeQueries=sum(bool(v["linkedTarget"]) for v in views),
            )
        )
        for view in views:
            i = view["id"]
            gold = proofs[i]
            file = gold["document"]
            req = gold["witness"]
            first = view["firstHit"]
            target = view["linkedTarget"]
            hit_doc = first[0]
            original_source = docs[file]
            for arm, alias in [("raw125", "fixed125"), ("near125", "near125")]:
                actual = view["arms"][arm]
                ref = sealed[i, alias]
                assert actual["ranges"] == ref["ranges"] and actual["tokens"] == ref["tokens"]
            trig = []
            for name, a, b, heading, xpath in view["triggerFields"]:
                displayed = docs[name].text[a:b]
                body = displayed.partition("\n")[2]
                trig.append(
                    dict(
                        heading=heading,
                        xpath=xpath,
                        **overlap(q[i]["question"], body),
                        titleComparedWithField=overlap(gold["gold"]["QUESTION_TITLE"], body),
                    )
                )
            fit = fits(original_source, first, req) if hit_doc == file else {}
            within = bool(target and target[0] == file and all(a >= target[1] and b <= target[2] for a, b, _, _ in req))
            linked_in_original = [
                r
                for r in pairs_by_document[file]
                if all(x >= r["target"][1] and y <= r["target"][2] for x, y, _, _ in req)
            ]
            rec = dict(
                id=i,
                panel=panel,
                originalFile=file,
                question=q[i]["question"],
                sourceArticleHasRelation=bool(pairs_by_document[file]),
                officialMarkInsideAnyTrueAnswerField=bool(linked_in_original),
                activated=bool(target),
                firstFileCorrect=hit_doc == file,
                sourceTriggerOverlap=trig,
                linkedTarget=target,
                destinationContainsMark=within,
                destinationAlsoChosenByRoleOnly=bool(target and target == view["roleOnlyChoice"]),
                destinationOverlapsTopRaw=view["targetOverlapsFirstHit"],
                goldAnswerTokens=tokens(gold["gold"]["ANSWER"]),
                originalHitTokens=view["firstCost"],
                wholeDestinationTokens=view["targetBudget"],
                **fit,
            )
            if target:
                same = docs[hit_doc]
                ts = reader.Span(target[0], target[1], target[2])
                whole = [same.card(reader.Span(*first))]
                whole.extend(same.card(s) for s in reader.gaps(ts, [(first[1], first[2])]))
                rec["firstHitAndWholeFieldTokens"] = tokens("\n\n".join(whole))
            result = {}
            for arm, v in view["arms"].items():
                content = "\n\n".join(docs[k].card(reader.Span(k, a, b)) for k, a, b in v["ranges"])
                assert tokens(content) == v["tokens"] <= 300 and study.qc.digest(content.encode()) == v["textSHA256"]
                exposed = [(a, b) for k, a, b in v["ranges"] if k == file]
                ok, fraction = techqa_sections.assess(req, exposed)
                result[arm] = dict(
                    complete=ok,
                    coverage=fraction,
                    tokens=v["tokens"],
                    docVisible=bool(exposed),
                    differsFromRaw=v["ranges"] != view["arms"]["raw125"]["ranges"],
                    textSHA256=v["textSHA256"],
                )
            rec["outcomes"] = result
            rows.append(rec)
            if rec["activated"] and result["raw125"]["complete"] != result["pair"]["complete"]:
                joined.append(
                    dict(
                        id=i,
                        panel=panel,
                        raw125=result["raw125"]["complete"],
                        pair=result["pair"]["complete"],
                        sourceTitle=meta[file]["title"],
                        questionTitle=gold["gold"]["QUESTION_TITLE"],
                        triggerLabels=[s["heading"] for s in trig],
                        destinationLabel=target[3],
                        alsoByName=rec["destinationAlsoChosenByRoleOnly"],
                        originalFile=file,
                        firstFile=hit_doc,
                    )
                )
    summaries = []
    for cohort in ("all", "A", "B"):
        cs = [r for r in rows if cohort == "all" or r["panel"] == cohort]
        for subset in ("all", "active", "inactive", "correct-active", "source-has-relation", "source-has-no-relation"):
            tests = {
                "all": lambda r: True,
                "active": lambda r: r["activated"],
                "inactive": lambda r: not r["activated"],
                "correct-active": lambda r: r["activated"] and r["firstFileCorrect"],
                "source-has-relation": lambda r: r["sourceArticleHasRelation"],
                "source-has-no-relation": lambda r: not r["sourceArticleHasRelation"],
            }
            ss = [r for r in cs if tests[subset](r)]
            if not ss:
                continue
            arms = {}
            for arm in fields.ARMS:
                z = [r["outcomes"][arm] for r in ss]
                delta = np.array(
                    [int(r["outcomes"]["pair"]["complete"]) - int(r["outcomes"][arm]["complete"]) for r in ss]
                )
                rng = np.random.default_rng(6172026)
                by = defaultdict(list)
                for j, r in enumerate(ss):
                    by[r["panel"]].append(j)
                sims = sum(delta[rng.choice(ind, size=(10000, len(ind)))].sum(axis=1) for ind in by.values()) / len(ss)
                arms[arm] = dict(
                    n=len(ss),
                    complete=sum(a["complete"] for a in z),
                    meanCoverage=mean(a["coverage"] for a in z),
                    anyFile=sum(a["docVisible"] for a in z),
                    meanTokens=mean(a["tokens"] for a in z),
                    modified=sum(a["differsFromRaw"] for a in z),
                    pairedOnly=int((delta == 1).sum()),
                    controlOnly=int((delta == -1).sum()),
                    pairedDeltaPP=100 * float(delta.mean()),
                    sourceCluster95PP=(100 * np.quantile(sims, [0.025, 0.975])).tolist(),
                )
            activated = [r for r in ss if r["activated"]]
            over = [max(s["longestSharedConsecutiveWords"] for s in r["sourceTriggerOverlap"]) for r in activated]
            intersect = [r for r in activated if r["destinationContainsMark"]]
            summaries.append(
                dict(
                    cohort=cohort,
                    subset=subset,
                    arms=arms,
                    activation=dict(
                        n=len(ss),
                        activated=len(activated),
                        fromCorrectFile=sum(r["firstFileCorrect"] for r in activated),
                        targetFieldContainsOfficialAnswer=len(intersect),
                        minimumAnswerCanFitAfterOriginalHit=sum(
                            r["hitAndMinimalMarkedCardTokens"] <= 300 for r in intersect
                        ),
                        entireFieldFitsWithHit=sum(r["firstHitAndWholeFieldTokens"] <= 300 for r in activated),
                        anyEligibleOfficialSourceFieldContainsMark=sum(
                            r["officialMarkInsideAnyTrueAnswerField"] for r in ss
                        ),
                        sameFieldAsRoleOnly=sum(r["destinationAlsoChosenByRoleOnly"] for r in activated),
                        firstHitTouchesSelectedDestination=sum(r["destinationOverlapsTopRaw"] for r in activated),
                        medianLongestConsecutiveQuestionWords=median(over) if over else None,
                        sharedFiveOrMore=sum(n >= 5 for n in over),
                        sharedTenOrMore=sum(n >= 10 for n in over),
                    ),
                )
            )
    study.write_once(
        fields.OUT / "results.json",
        dict(
            freeze=study.filehash(fields.OUT / "freeze.json"),
            openings=panels,
            notes=reach,
            summary=summaries,
            pairedChanges=joined,
            rows=rows,
        ),
    )
    for r in summaries:
        if r["subset"] in ("all", "active"):
            print(
                r["cohort"], r["subset"], {k: v["complete"] for k, v in r["arms"].items()}, r["activation"], flush=True
            )


if __name__ == "__main__":
    score()
