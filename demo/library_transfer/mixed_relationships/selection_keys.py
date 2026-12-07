"""After source freeze, encode publisher responses and original evidence locations for the independent evaluator."""

import json
import re
import tarfile
from collections import Counter
from urllib.parse import unquote

from demo.library_transfer.natural_questions.prepare import annotations, project

from . import selection_common as c
from . import selection_material as mat


def evidence(doc, text, lo, hi):
    assert 0 <= lo < hi <= len(text)
    return dict(
        document=doc,
        start_line=text.count("\n", 0, lo) + 1,
        end_line=text.count("\n", 0, hi - 1) + 1,
        start=lo,
        end=hi,
        quote=text[lo:hi],
    )


def literal(doc, text, value, base=0):
    lo = text.index(value, base)
    return evidence(doc, text, lo, lo + len(value))


def phrase(text, s):
    m = list(re.finditer(r"[^\W_]+", text, re.UNICODE))
    w = c.norm(s).split()
    words = [x.group().casefold() for x in m]
    for i in range(len(words) - len(w) + 1):
        if w and words[i : i + len(w)] == w:
            return m[i].start(), m[i + len(w) - 1].end()
    return None


def oneline(s):
    return " ".join(str(s).split())


def fmt(public, scope, ans, alternatives, kind, details):
    uniq = []
    for path in alternatives:
        if path and path not in uniq:
            uniq.append(path)
    fact = dict(text=ans, evidence=uniq[0] if uniq else [])
    if len(uniq) > 1:
        fact["alternatives"] = uniq[1:]
    return dict(
        id=public["id"],
        genre=scope["namespace"],
        kind=kind,
        question=public["question"],
        answer=ans,
        sourceDocument=scope["sourceDocument"],
        sourceTable=scope["sourceTable"],
        cohort=scope["cohort"],
        facts=[fact],
        publishedEvidence=details,
    )


def linked(key, r, doc):
    tab = c.read(c.OUT / "blobs" / (r["tableBlob"] + ".json"))
    linked = c.read(c.OUT / "blobs" / (r["passageBlob"] + ".json"))
    lines = [oneline(tab[k]) for k in ("title", "section_title", "intro", "section_text")]
    lines += [" | ".join(oneline(col[0]) for col in tab["header"])]
    lines.extend(" | ".join(oneline(col[0]) for col in row) for row in tab["data"])
    full = "\n".join(lines)

    def tabline(i):
        a = sum(len(s) + 1 for s in lines[:i])
        return evidence(doc, full, a, a + len(lines[i]))

    ans = key["answer-text"]
    alt = []
    filtered = []
    for original in key["answer-node"]:
        _, (ri, ci), target, kind = original
        if not (0 <= ri < len(tab["data"]) and 0 <= ci < len(tab["data"][ri])):
            continue
        row = tab["data"][ri]
        cell, links = row[ci]
        core = [tabline(4), tabline(5 + ri)]
        if kind == "passage" and target in links and target in linked:
            label = unquote(target.removeprefix("/wiki/")).replace("_", " ")
            body = linked[target]
            view = label + "\n" + body
            hit = phrase(view, ans)
            if not hit:
                continue
            did = "article-" + c.digest(target + "\0" + body)[:12]
            # Endpoints identify the original passage sentence/line that contains the answer, plus the row and header.
            a, b = hit
            lo = view.rfind("\n", 0, a) + 1
            hi = view.find("\n", b)
            core.append(evidence(did, view, lo, hi if hi >= 0 else len(view)))
        elif kind == "table" and phrase(oneline(cell), ans):
            pass
        else:
            continue
        alt.append(core)
        filtered.append(dict(row=ri, column=ci, kind=kind, target=target))
    return (
        ans,
        alt,
        dict(
            kind="hybridqa-official-weak-trace",
            originalNodes=key["answer-node"],
            verifiedAnswerNodes=filtered,
            sourceTable=r["table"],
            tableBlob=r["tableBlob"],
            passageBlob=r["passageBlob"],
        ),
    )


def raw_gold():
    with tarfile.open(c.DATA / "qasper.tgz") as f:
        papers = json.load(f.extractfile("qasper-train-v0.3.json"))
    quality = {}
    for s in (c.DATA / "quality-dev.jsonl").open():
        v = json.loads(s)
        for q in v["questions"]:
            quality[q["question_unique_id"]] = q
    financial = {v["table"]["uid"]: v for v in c.read(c.DATA / "tatqa.json")}
    gov = c.read(c.DATA / "d2-doc.json")["doc_data"]
    dialogs = c.read(c.DATA / "d2-validation.json")["dial_data"]
    return papers, quality, financial, gov, dialogs


def ordinary(r, doc, text, raw):
    papers, quality, fin, gov, dialogs = raw
    q = r["q"]
    qid = q["upstreamQuestion"]
    key = q["scheme"]
    uid = r["upstream"]
    if key == "quality-choice":
        k = quality[qid]
        label = k["gold_label"]
        assert 1 <= label <= len(k["options"])
        return (
            k["options"][label - 1],
            [],
            dict(
                kind="quality-choice-without-published-passage",
                goldLabel=label,
                sourceArticle=uid,
                upstreamQuestion=qid,
            ),
        )
    if key == "qasper":
        question = next(x for x in papers[uid]["qas"] if x["question_id"] == qid)
        ann = next(x["answer"] for x in question["answers"] if x["annotation_id"] == q["loc"])
        ans = ann["free_form_answer"] or ", ".join(ann["extractive_spans"])
        if not ans and ann["yes_no"] is not None:
            ans = "Yes" if ann["yes_no"] else "No"
        assert ans and not ann["unanswerable"]
        ev = [literal(doc, text, v) for v in ann["evidence"]]
        return (
            ans,
            [ev],
            dict(
                kind="qasper-published-paragraphs",
                sourcePaper=uid,
                upstreamQuestion=qid,
                publisherAnnotation=q["loc"],
                evidence=ev,
            ),
        )
    if key == "tatqa-text":
        record = fin[uid]
        case = next(x for x in record["questions"] if x["uid"] == qid)
        ans = case["answer"]
        ans = ", ".join(str(v) for v in ans) if isinstance(ans, list) else str(ans)
        if case["scale"] and case["scale"].lower() not in ans.lower():
            ans += " " + case["scale"]
        paragraphs = {str(x["order"]): x["text"] for x in record["paragraphs"]}
        ev = [literal(doc, text, paragraphs[str(k)]) for k in case["rel_paragraphs"]]
        return (
            ans,
            [ev],
            dict(
                kind="tatqa-published-report-paragraphs",
                answerFrom=case["answer_from"],
                sourceTableUID=uid,
                upstreamQuestion=qid,
                paragraphOrders=case["rel_paragraphs"],
                evidence=ev,
            ),
        )
    domain, did, uidx = q["loc"]
    dia = next(x for x in dialogs[domain][uid] if x["dial_id"] == did)
    off = next(i for i, x in enumerate(dia["turns"]) if x["turn_id"] == uidx)
    user, agent = dia["turns"][off : off + 2]
    assert user["utterance"] == q["question"]
    source = gov[domain][uid]
    assert text == source["doc_text"]
    refs = [source["spans"][str(z["sp_id"])] for z in agent["references"]]
    ev = [evidence(doc, text, z["start_sp"], z["end_sp"]) for z in refs]
    return (
        agent["utterance"],
        [ev],
        dict(
            kind="doc2dial-published-reply-spans",
            dialogue=did,
            sourceTitle=uid,
            sourceUserTurn=uidx,
            respondSolutionTurn=agent["turn_id"],
            evidence=ev,
        ),
    )


def natural(z, doc, txt):
    text, pos, _ = project(z["document"]["tokens"])
    assert text == txt
    keys = z["annotations"]
    ann = annotations(z, pos)
    yes = [s for s in keys["yes_no_answer"] if s >= 0]
    shorts = [x for s in keys["short_answers"] for x in s["text"]]
    if yes:
        ans = ["No", "Yes"][Counter(yes).most_common(1)[0][0]]
        kind = "yes-no"
    elif shorts:
        ans = Counter(shorts).most_common(1)[0][0]
        kind = "short"
    elif ann["long"]:
        a, b = Counter(tuple(x) for x in ann["long"]).most_common(1)[0][0]
        ans = txt[a:b]
        kind = "long-passage"
    else:
        ans = "The supplied source does not establish an answer to this question."
        kind = "publisher-null"
    alt = [[evidence(doc, txt, a, b)] for a, b in ann["long"]]
    return (
        ans,
        alt,
        dict(
            kind="natural-questions-" + kind,
            originalID=z["id"],
            originalURL=z["document"]["url"],
            shortTextVariants=shorts,
            yesNoVotes=keys["yes_no_answer"],
            annotations=ann,
        ),
    )


def build():
    lock = c.read(c.OUT / "source-lock.json")
    assert all(c.digest((c.OUT / f).read_bytes()) == h for f, h in lock["core"].items())
    ordinary_keys = raw_gold()
    groups = {k: c.read(c.OUT / (k + "-selection.json"))["groups"] for k in ("table", "prose", "interference")}
    hq = {x["question_id"]: x for x in c.read(c.DATA / "hybridqa-dev.json")}
    nq = mat.nq_rows([z for rs in groups["interference"].values() for z in rs], with_annotations=True)
    out = {}
    for p in "AB":
        ds = c.OUT / p
        qs = {r["id"]: r for r in c.read(ds / "questions.json")}
        sc = {r["id"]: r for r in c.read(ds / "scope.json")}
        material = {r["document"]: (ds / r["path"]).read_text() for r in c.read(ds / "library.json")["documents"]}
        result = []

        def put(k, ans, ev, detail, result=result, qs=qs, sc=sc):
            result.append(fmt(qs[k], sc[k], ans, ev, detail["kind"], detail))

        for r in groups["table"][p]:
            if r["role"] == "question":
                k = mat.qid("hybridqa", r["id"])
                put(k, *linked(hq[r["id"]], r, sc[k]["sourceDocument"]))
        for r in groups["prose"][p]:
            if r["role"] == "question":
                k = mat.qid(r["namespace"], r["q"]["upstreamQuestion"])
                did = sc[k]["sourceDocument"]
                put(k, *ordinary(r, did, material[did], ordinary_keys))
        for r in groups["interference"][p]:
            k = mat.qid(r["namespace"], r["upstream"])
            did = sc[k]["sourceDocument"]
            put(k, *natural(nq[r["upstream"]], did, material[did]))
        assert len(result) == len(qs) and {r["id"] for r in result} == qs.keys()
        c.write(ds / "eval/gold.json", sorted(result, key=lambda q: q["id"]))
        out[p] = {
            "questions": len(qs),
            "goldSHA256": c.digest((ds / "eval/gold.json").read_bytes()),
            "sourceSHA256": c.digest((ds / "library.json").read_bytes()),
            "evidenceAvailable": sum(bool(z["facts"][0]["evidence"]) for z in result),
        }
    seal = c.OUT / "selection-lock.json"
    if seal.exists():
        prior = c.read(seal)
        assert prior["panels"] == out and prior["sourceLock"] == c.digest((c.OUT / "source-lock.json").read_bytes())
        with tarfile.open(c.OUT / "selection-code-at-freeze.tar.gz") as archive:
            assert all(c.digest(archive.extractfile(f).read()) == h for f, h in prior["program"].items())
    else:
        c.write(
            seal,
            dict(
                sourceLock=c.digest((c.OUT / "source-lock.json").read_bytes()),
                panels=out,
                program={f.name: c.digest(f.read_bytes()) for f in sorted(c.CODE.glob("selection*.py"))},
            ),
        )
    print(out, flush=True)


if __name__ == "__main__":
    build()
