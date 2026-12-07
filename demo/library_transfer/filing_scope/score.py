"""Evaluate sealed, question-only search packets against the original zero-indexed PDF evidence pages."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from .index import WIDTHS
from .prepare import OUT, QUEST, TEMP, read_lines
from .search import CAP, Search

CONTROL = ("flat190", "near190", "flat425", "near425")
WORD = re.compile(r"\w+", re.UNICODE)


def unpack(view, page_view, docs):
    spans = defaultdict(list)
    parts = []
    for i, group in enumerate(view["blocks"], 1):
        assert group and len({tuple(x[0]) for x in group}) == 1
        doc, pg = group[0][0]
        page = page_view[(doc, pg)]
        content = []
        for _, a, b in group:
            assert 0 <= a < b <= len(page["text"])
            content.append(page["text"][a:b])
        spans[(docs[doc]["gitBlob"], pg)].extend(content)
        parts.append(f"[S{i}] {page['title']}\n" + "\n".join(content))
    rendered = "\n\n".join(parts)
    assert tokens(rendered) == view["tokens"] <= CAP
    return spans, rendered


def evidence(q, by_id):
    return [((by_id[x["doc_name"]]["gitBlob"], x["evidence_page_num"]), x["evidence_text"]) for x in q["evidence"]]


def wordseq(s):
    return WORD.findall(s.casefold())


def shingles(words, size):
    return {tuple(words[j : j + size]) for j in range(len(words) - size + 1)}


def evaluate(view, answers, reader):
    spans, _ = unpack(view, reader.page_view, reader.docs)
    addresses = set(k for k, _ in answers)
    page_coverage = len(addresses.intersection(spans)) / len(addresses)
    visible_files = {b for b, _ in spans}
    exact = []
    phrase = []
    for key, text in answers:
        wanted = wordseq(text)
        width = min(4, len(wanted))
        if not width:
            continue
        needed = shingles(wanted, width)
        delivered = set()
        chunks = [wordseq(s) for s in spans.get(key, ())]
        string = " " + " ".join(wanted) + " "
        exact.append(any(string in " " + " ".join(w) + " " for w in chunks))
        for w in chunks:
            delivered.update(shingles(w, width))
        phrase.append(len(needed.intersection(delivered)) / len(needed))
    return dict(
        allPages=addresses.issubset(spans),
        pageRecall=page_coverage,
        allFiles=all(blob in visible_files for blob, _ in addresses),
        firstFile=reader.docs[view["top"][0]]["gitBlob"] in {b for b, _ in addresses},
        allExactOfficialText=bool(exact) and len(exact) == len(answers) and all(exact),
        meanOfficialPhraseRecall=mean(phrase) if phrase else None,
        tokens=view["tokens"],
        scopeMS=view.get("scopeMS", 0),
        renderMS=view.get("renderMS", 0),
    )


def reselected_ci(rows):
    rng = np.random.default_rng(91827)
    arms = [*CONTROL, "primary190"]
    by_panel = [
        np.asarray([[r["arms"][a]["allPages"] for a in arms] for r in rows if r["panel"] == p], dtype=np.float64)
        for p in "AB"
    ]
    draws = [panel[rng.integers(len(panel), size=(5000, len(panel)))].sum(axis=1) for panel in by_panel]
    scores = (draws[0] + draws[1]) / len(rows)
    contrast = scores[:, -1] - scores[:, :-1].max(axis=1)
    return [round(float(x) * 100, 2) for x in np.quantile(contrast, [0.025, 0.975])]


def group(rows):
    names = list(rows[0]["arms"])
    out = {}
    for name in names:
        arms = [r["arms"][name] for r in rows]
        out[name] = dict(
            n=len(arms),
            allPages=sum(x["allPages"] for x in arms),
            allFiles=sum(x["allFiles"] for x in arms),
            firstFile=sum(x["firstFile"] for x in arms),
            allExactOfficialText=sum(x["allExactOfficialText"] for x in arms),
            pageRecall=mean(x["pageRecall"] for x in arms),
            meanPhraseRecall=mean(
                x["meanOfficialPhraseRecall"] for x in arms if x["meanOfficialPhraseRecall"] is not None
            ),
            meanTokens=mean(x["tokens"] for x in arms),
            medianRenderMS=median(x["renderMS"] for x in arms),
            medianScopeMS=median(x["scopeMS"] for x in arms),
        )
    return out


def outcome(rows):
    all_rows = group(rows)

    def delta(g):
        return g["primary190"]["allPages"] - max(g[a]["allPages"] for a in CONTROL)

    panels = {p: group([r for r in rows if r["panel"] == p]) for p in "AB"}
    change = delta(all_rows)
    checks = dict(
        fivePercentagePoints=(100 * change >= 5 * len(rows)),
        positiveEachPanel=all(delta(v) > 0 for v in panels.values()),
        noWorseThanIssuer=(all_rows["primary190"]["allPages"] >= all_rows["issuer190"]["allPages"]),
    )
    return dict(
        all=all_rows,
        panels=panels,
        byAvailability={
            k: group(subset)
            for k, subset in ((str(v), [r for r in rows if r["scoped"] == v]) for v in (True, False))
            if subset
        },
        byQuestionType={
            k: group([r for r in rows if r["questionType"] == k]) for k in sorted({r["questionType"] for r in rows})
        },
        differenceVsBestInRecoveredQuestions=change,
        paired95ReselectBestPP=reselected_ci(rows),
        adoptionChecks=checks,
        passSourceGate=all(checks.values()),
    )


def score(kind):
    questions = {q["financebench_id"]: q for q in read_lines(QUEST)}
    cohorts = study.read(OUT / "eval-cohorts.json")
    readers = {w: Search(w, True) for w in WIDTHS}
    docs = readers[190].docs
    by_id = {d["id"]: d for d in docs}
    audit = {v["blob"]: v["pages"] for v in study.read(OUT / "source-audit.json")["originals"]}
    receipts = {w: study.read(OUT / f"{kind}-search-{w}.json") for w in WIDTHS}
    rows = []
    cost = defaultdict(list)
    qids = [c["id"] for c in cohorts]
    for w in WIDTHS:
        assert set(qids) == set(receipts[w]["receipts"])
    for j, c in enumerate(cohorts):
        q = questions[c["id"]]
        labels = evidence(q, by_id)
        assert all(0 <= p < audit[b] for (b, p), _ in labels)
        row = dict(
            id=c["id"],
            panel=c["panel"],
            questionType=c["kind"],
            declaredFile=c["declaredFile"],
            officialAddressCount=len(set(k for k, _ in labels)),
            arms={},
            ordinaryRank={},
        )
        for w, reader in readers.items():
            directory = TEMP / f"{kind}-rank-v2-{w}"
            path = directory / (c["id"] + ".json.gz")
            assert study.filehash(path) == receipts[w]["receipts"][c["id"]]
            with gzip.open(path, "rt") as f:
                packet = json.load(f)
            ranks = np.load(directory / (c["id"] + ".npy"))
            assert ranks.size == len(reader.coords)
            if w == 190:
                tr = packet["views"]["primary"]["trace"]
                row["scoped"] = bool(len(tr["issuers"]) == 1)
                row["primaryTrace"] = tr
                row["deictic"] = bool(
                    re.search(
                        r"\b(?:this|the provided|the attached|the accompanying)\s+"
                        r"(?:company|filing|report|document|10[- ]?[qk])",
                        q["question"],
                        re.I,
                    )
                )
            for arm, v in packet["views"].items():
                row["arms"][arm + str(w)] = evaluate(v, labels, reader)
            cost[w].append(1000 * packet["lookupSeconds"])
            rd = reader.coords[ranks]
            visible_docs = {
                blob: np.asarray([i for i, d in enumerate(docs) if d["gitBlob"] == blob]) for (blob, _), _ in labels
            }
            depths = [
                np.flatnonzero(np.isin(rd[:, 0], visible_docs[b]) & (rd[:, 1] == pg))
                for b, pg in sorted(set(k for k, _ in labels))
            ]
            row["ordinaryRank"][str(w)] = [(int(x[0]) + 1 if len(x) else None) for x in depths]
            # Known-file sensitivity, only after rankings are sealed, never in the primary denominator.
            declared = by_id[c["declaredFile"]]["gitBlob"]
            ids = [i for i, d in enumerate(docs) if d["gitBlob"] == declared]
            filtered = ranks[np.isin(rd[:, 0], ids)]
            oracle = reader.pack(filtered, None, False)
            oracle["top"] = list(reader.coords[filtered[0], :2])
            row["arms"][f"givenFile{w}"] = evaluate(oracle, labels, reader)
        rows.append(row)
        if j % 30 == 0:
            print(kind, "scored", j + 1, flush=True)
    result = outcome(rows)
    avail = Counter((r["scoped"], r["deictic"]) for r in rows)
    result.update(
        kind=kind,
        n=len(rows),
        medianLookupMS={str(k): median(v) for k, v in cost.items()},
        availability={str(k): v for k, v in avail.items()},
        goldSource=study.filehash(QUEST),
        searchReceipts={str(w): study.filehash(OUT / f"{kind}-search-{w}.json") for w in WIDTHS},
    )
    study.write_once(OUT / f"{kind}-scored-rows.json", rows)
    study.write_once(OUT / f"{kind}-outcomes.json", result)
    print(kind, "all pages by reader", {a: v["allPages"] for a, v in result["all"].items()}, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=["bm25", "hybrid"])
    score(cli.parse_args().kind)
