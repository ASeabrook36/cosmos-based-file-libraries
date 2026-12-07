"""Replay every published mixed OCR question using the original fixed 500-token passage ranking."""

import ast
import hashlib
import json
import re
import shutil
import unicodedata
from collections import defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy.reader import Source
from demo.library_transfer.mixed_operations.reader import load, store
from demo.library_transfer.published_pdf import prepare as pdf
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens
from demo.library_transfer.visual_index import text_rank

from .reader import ARMS, BUDGETS, positions, render

OUT = study.RECORDS / "affordable-pages" / "visual"
INPUT = text_rank.OUT / "rankings" / "mixed" / "text.json.gz"


def sources():
    pages, qs, texts = text_rank.inputs("mixed")
    views = []
    coords = []
    offsets = []
    doc_ids = []
    units = []
    same = defaultdict(list)
    for i, p in enumerate(pages):
        raw = texts[p["id"]]
        skip = raw.index("\n") + 1 if p["collection"] == "scan" and raw.startswith("# ") else 0
        body = raw[skip:]
        views.append(dict(title=p["file"] + " | page " + str(p["page"]), text=body))
        offsets.append(skip)
        same[p["file"]].append(i)
        if body.strip():
            s = Source(p["id"], body)
            for w in s.windows(s.root, 500):
                coords.append((i, w.lo, w.hi))
                doc_ids.append(p["file"])
                units.append(body[w.lo : w.hi])
    nonempty = set(doc_ids)
    for doc, inds in same.items():
        if doc not in nonempty:
            for i in inds:
                coords.append((i, 0, 0))
                doc_ids.append(doc)
                units.append("")
    return pages, qs, views, coords, offsets, doc_ids, units


def ranks():
    cache = OUT / "same-ranks.json.gz"
    if cache.exists():
        return load(cache)
    pages, qs, views, coords, offsets, doc_ids, units = sources()
    old = load(INPUT)
    assert old["ids"] == [p["id"] for p in pages]
    # Keep the prior study's vector DB immutable. Its text embeddings are content addressed.
    orig = pdf.DATA / "visual-search-text-mixed.sqlite"
    dest = pdf.DATA / "affordable-pages-mixed-text.sqlite"
    if not dest.exists():
        shutil.copyfile(orig, dest)
    with DenseEncoder(dest) as enc:
        flat = Hybrid(units, enc)
        assert enc.inferred == 0, "All original corpus passage vectors must be reused"
        results = {}
        try:
            for q in qs:
                vec = enc.encode([q["question"]])[0]
                scores = flat.scores(q["question"], vec)
                order = np.argsort(-scores, kind="stable").tolist()
                raw = [
                    [p, a + offsets[p] if a != b else a, b + offsets[p] if a != b else b]
                    for p, a, b in [coords[i] for i in order[:35]]
                ]
                assert raw == old["results"][q["id"]]["bestSpans"], q["id"]
                assert list(dict.fromkeys(coords[j][0] for j in order)) == old["results"][q["id"]]["passage"]
                results[q["id"]] = order
        finally:
            flat.db.close()
        data = dict(
            sourceRankSHA=study.filehash(INPUT),
            top35Compared=len(qs),
            pageOrderCompared=len(qs),
            sourceVectorsReused=len(set(units)),
            originalQueryVectorRecomputations=enc.inferred,
            sourceCoordinateSHA=hashlib.sha256(json.dumps(coords).encode()).hexdigest(),
            results=results,
        )
    store(cache, data)
    return data


def normalized(text):
    return " ".join(
        unicodedata.normalize("NFKC", str(text))
        .casefold()
        .translate(str.maketrans({"−": "-", "’": "'", "‘": "'", "“": '"', "”": '"'}))
        .split()
    )


def contains(fragment, literal):
    needle = normalized(literal)
    if not needle:
        return False
    amount = bool(re.fullmatch(r"[$£€]?[+-]?\d[\d,.]*%?", needle))
    left = r"(?<![\w.,+\-])" if amount else r"(?<!\w)"
    right = r"(?!\w|[.,]\d|%)" if amount else r"(?!\w)"
    return re.search(left + re.escape(needle) + right, fragment) is not None


def substantive(value):
    s = normalized(value)
    return sum(c.isalnum() for c in s) >= 3 and s not in {
        "yes",
        "no",
        "true",
        "false",
        "none",
        "n/a",
        "unknown",
        "not answerable",
    }


def found(answers, pieces):
    return any(alternative and all(any(contains(t, v) for t in pieces) for v in alternative) for alternative in answers)


def keys(questions):
    answer = {}
    original = study.read(pdf.DATA / "mmlong-samples-v2.json")
    for r in original:
        uid = study.qc.digest((r["doc_id"] + "\0" + r["question"]).encode())[:18]
        if uid not in questions:
            continue
        if r["answer_format"] == "List":
            values = ast.literal_eval(r["answer"])
            assert isinstance(values, (list, tuple))
        else:
            values = [r["answer"]]
        answer[uid] = [[str(v) for v in values]]
    for panel in "AB":
        for q in study.read(study.RECORDS / "scans" / panel / "gold.json"):
            answer[q["id"]] = [[v] for v in q["acceptedAnswers"]]
    refs = {
        q: v for digest in ("pdf", "scan") for q, v in study.read(text_rank.OUT / digest / "references.json").items()
    }
    assert set(questions) == set(refs) <= answer.keys()
    return refs, answer


def score():
    dest = OUT / "packets.json.gz"
    if dest.exists():
        return load(dest)
    pages, qs, views, coords, offsets, doc_ids, _ = sources()
    ranked = ranks()
    snapshot = {p["id"]: i for i, p in enumerate(pages)}
    refs, answer = keys({q["id"] for q in qs})
    rows = []
    for q in qs:
        uid = q["id"]
        ref = refs[uid]
        order = np.array(ranked["results"][uid])
        inv = positions(order)
        required = {snapshot[s] for s in ref["pages"]}
        valid = bool(ref["answerable"] and ref["validPageNumbers"] and required)
        variants = answer[uid]
        sub = [x for x in variants if any(substantive(v) for v in x)]
        complete_ocr = [normalized(views[i]["text"]) for i in required]
        eligible = valid and found(sub, complete_ocr)
        anyliteral = valid and found(variants, complete_ocr)
        row = dict(
            id=uid,
            file=ref["file"],
            panel=ref["panel"],
            collection=ref["collection"],
            valid=valid,
            answerable=ref["answerable"],
            pagesProvided=sorted(required),
            validAddresses=ref["validPageNumbers"],
            substantiveVariant=bool(sub),
            observableSubstantive=eligible,
            observableAny=anyliteral,
            results={},
        )
        for budget in BUDGETS:
            views_at = {}
            for arm in ARMS:
                got = render(views, coords, order, doc_ids, budget, arm, inverse=inv)
                present = set()
                segments = []
                stitch = []
                for j, block in enumerate(got["blocks"]):
                    assert len({a for a, _, _ in block}) == 1 and block
                    page = block[0][0]
                    t = views[page]["text"]
                    assert all(0 <= a < b <= len(t) for _, a, b in block)
                    pieces = [t[a:b] for _, a, b in block]
                    if any(s.strip() for s in pieces):
                        present.add(page)
                    if page in required:
                        segments += [normalized(v) for v in pieces]
                    stitch.append(f"[S{j + 1}] {views[page]['title']}\n" + "\n".join(pieces))
                assert tokens("\n\n".join(stitch)) == got["tokens"] <= budget
                if got["expanded"]:
                    page = coords[order[0]][0]
                    assert got["blocks"][0] == [(page, 0, len(views[page]["text"]))]
                views_at[arm] = dict(
                    **got,
                    allPages=bool(valid and required <= present),
                    literal=bool(eligible and found(sub, segments)),
                    anyLiteral=bool(anyliteral and found(variants, segments)),
                )
            if not views_at["whole"]["expanded"]:
                assert views_at["whole"]["blocks"] == views_at["near"]["blocks"]
            row["results"][str(budget)] = views_at
        rows.append(row)
    store(dest, rows)
    return rows


def compare(rows, budget, measure, eligible):
    group = [r for r in rows if r[eligible]]
    counts = {arm: sum(r["results"][budget][arm][measure] for r in group) for arm in ARMS}
    if not group:
        return dict(n=0, counts=counts)
    clusters = defaultdict(lambda: defaultdict(list))
    for r in group:
        flags = [int(r["results"][budget][a][measure]) for a in ARMS] + [1]
        clusters[r["collection"], r["panel"]][r["file"]].append(flags)
    rng = np.random.default_rng(830173)
    res = np.zeros((5000, 4))
    for stratum in clusters.values():
        samples = np.array([np.sum(v, axis=0) for v in stratum.values()])
        res += samples[rng.integers(0, len(samples), (len(res), len(samples)))].sum(axis=1)
    diff = 100 * (res[:, 2] - np.maximum(res[:, 0], res[:, 1])) / res[:, 3]
    return dict(
        n=len(group),
        sourceFiles=len({r["file"] for r in group}),
        counts=counts,
        gainPP=100 * (counts["whole"] - max(counts["flat"], counts["near"])) / len(group),
        interval95PP=np.quantile(diff, [0.025, 0.975]).tolist(),
    )


def report():
    rows = score()
    m = {}
    for name, group in (
        ("all", rows),
        ("pdf", [r for r in rows if r["collection"] == "pdf"]),
        ("scan", [r for r in rows if r["collection"] == "scan"]),
        ("A", [r for r in rows if r["panel"] == "A"]),
        ("B", [r for r in rows if r["panel"] == "B"]),
    ):
        m[name] = {}
        for b in map(str, BUDGETS):
            m[name][b] = {
                k: compare(group, b, k, e)
                for k, e in (
                    ("literal", "observableSubstantive"),
                    ("allPages", "valid"),
                    ("anyLiteral", "observableAny"),
                )
            }
            m[name][b]["expanded"] = sum(r["results"][b]["whole"]["expanded"] for r in group)
            m[name][b]["resource"] = {
                a: dict(
                    meanTokens=mean(r["results"][b][a]["tokens"] for r in group),
                    medianMS=median(r["results"][b][a]["renderMS"] for r in group),
                )
                for a in ARMS
            }
    sealed = dict(
        groups=m,
        allQuestions=len(rows),
        answerable=sum(r["answerable"] for r in rows),
        valid=sum(r["valid"] for r in rows),
        substantiveObservable=sum(r["observableSubstantive"] for r in rows),
        anyObservable=sum(r["observableAny"] for r in rows),
        ambiguousOrMissing=len(rows) - sum(r["valid"] for r in rows),
        originalRankSHA=study.filehash(INPUT),
        ranksSHA=study.filehash(OUT / "same-ranks.json.gz"),
        packetsSHA=study.filehash(OUT / "packets.json.gz"),
    )
    study.write_once(OUT / "results.json", sealed)
    lines = [
        "# Whole physical OCR page when it fits, with the original passage ranking",
        "",
        f"Across 322 original questions on 28 multipage PDF files and 96 one-page scans, {sealed['answerable']} have published answers and {sealed['valid']} have nonempty, completely valid evidence-page addresses. Of those, {sealed['substantiveObservable']} have a substantive published answer that actually occurs on the marked OCR pages. {sealed['anyObservable']} have a literal answer when short or generic values are also admitted.",
        "",
        "| Evidence cap | Opened full first page / 322 | Substantive answer found on a correct page, flat / near / whole | Change vs stronger ordinary control, 95% file interval | All marked pages reached, flat / near / whole | Mean shown tokens, flat / near / whole |",
        "|---:|---:|---|---|---|---|",
    ]
    for b in map(str, BUDGETS):
        v = m["all"][b]
        l = v["literal"]
        p = v["allPages"]
        lo, hi = l["interval95PP"]
        cols = lambda d: " / ".join(str(d[a]) for a in ARMS)
        emit = lambda d: " / ".join(f"{d[a]['meanTokens']:.0f}" for a in ARMS)
        lines.append(
            f"| {b} | {v['expanded']} | {cols(l['counts'])} of {l['n']} | {l['gainPP']:+.1f} pp [{lo:+.1f}, {hi:+.1f}] | {cols(p['counts'])} of {p['n']} | {emit(v['resource'])} |"
        )
    explanation = {}
    for b in map(str, BUDGETS):
        categories = defaultdict(list)
        for r in rows:
            w = r["results"][b]["whole"]
            if not w["expanded"]:
                group = "no complete-page offer"
            elif w["blocks"][0][0][0] in r["pagesProvided"]:
                group = "first page is marked"
            else:
                group = "another first page"
            categories[group].append(r)
        explanation[b] = {}
        for name, all_rows in categories.items():
            subset = [r for r in all_rows if r["observableSubstantive"]]
            changes = [
                int(r["results"][b]["whole"]["literal"]) - int(r["results"][b]["near"]["literal"]) for r in subset
            ]
            explanation[b][name] = {
                "all": len(all_rows),
                "eligible": len(subset),
                "gains": changes.count(1),
                "losses": changes.count(-1),
            }
    study.write_once(OUT / "first-hit-diagnostic.json", explanation)
    lines += [
        "",
        "For the substantive content endpoint, the following comparison isolates the cases in which the first page actually fit. Page correctness uses publisher labels only after retrieval.",
        "",
        "| Cap | First-page relationship | Eligible questions | Whole gains / losses vs nearby |",
        "|---:|---|---:|---:|",
    ]
    for cap, groups in explanation.items():
        for label, x in sorted(groups.items()):
            lines.append(f"| {cap} | {label} | {x['eligible']} | {x['gains']} / {x['losses']} |")
    lines += [
        "",
        "The first 35 passage addresses and full deduplicated page order reproduced exactly for all 322 queries. All arms traverse up to 128 entries of the same complete ranking. Each citation includes its file and original page number. Synthetic scan filenames were removed from the OCR body and retained in the citation. A failed whole-page fit returned exactly the neighbor packet. Reconstructing every returned interval and its label reproduced the charged token count.",
        "",
        "The content score uses publisher answer text on a marked page. It matches Unicode-normalized, case-insensitive, whitespace-normalized literals with word boundaries. Numeric literals cannot match substrings of longer signed numbers, decimals or percentages. Scan alternatives are disjunctive. When the publisher requires a list, every list member must occur. A substantive alternative has at least one item with three letters or digits and excludes generic yes/no or missing-answer values. This score does not establish meaning, source attribution within a busy page, or adequacy for computation. The full-address score asks only whether any source text from every marked page was returned. It does not require the answer text.",
        "",
        "The 95% interval resamples original files within source collection and panel, retaining all their questions together and choosing the stronger ordinary reader anew in every draw. The two datasets and questions were already used in retrieval experiments. No new human questions, answer-model calls, Azure or hosted embeddings were used. The original index had discarded its query vectors. The pinned local encoder recreated transient query representations and reused every source-passage vector.",
        "",
        "[Per-collection and per-panel counts, controls and timing](results.json) · [Predeclared comparison](../../../.."
        + "/demo/library_transfer/affordable_pages/protocol.md)",
    ]
    (OUT / "readout.md").write_text("\n".join(lines) + "\n")
    print({b: m["all"][b]["literal"] for b in map(str, BUDGETS)}, flush=True)


if __name__ == "__main__":
    report()
