"""Compare long table windows, small locators, and rendering the whole source when it fits."""

from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from demo.library_transfer.claim_evidence import search as archive
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Node, Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens
from demo.library_transfer.verified_table_ops import operation, packets, score

from . import search

OUT = study.root_for("table-large-context")


def pack(src, doc, nodes, order, cap):
    p = Packet(src, doc, cap)
    for i in order:
        if cap - p.used < 15:
            break
        if not p.full(nodes[i], nodes[i]):
            p.crop(nodes[i], nodes[i])
    assert p.used == tokens("\n\n".join(p.parts)) <= cap
    assert p.parts == [p.card(a, b) for a, b in p.spans]
    return p


def run():
    files = [
        Path(__file__),
        search.HERE / "large_context.md",
        search.POOL / "reader-lock.json",
        study.TRIAL / "paper_tree/pack.py",
        study.TRIAL / "paper_tree/nodes.py",
        study.TRIAL / "reader/engine.py",
    ]
    study.write_once(
        OUT / "lock.json",
        dict(
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
            budgets=[900, 5000],
            widths=[190, 425, 5000],
            serving="Known source and shared frozen plan",
        ),
    )
    with DenseEncoder(search.TEMP / "wtq-original-vectors.sqlite") as enc:
        for panel in "AB":
            srcdir = search.POOL / panel
            upstream = study.read(srcdir / "openings/complete.json")["packets"]
            hashes = {}
            for q in study.read(srcdir / "questions.json"):
                qid = q["id"]
                doc = q["document"]
                target = OUT / panel / (qid + ".json.gz")
                if not target.exists():
                    original = srcdir / "openings" / (qid + ".json.gz")
                    assert study.filehash(original) == upstream[qid]
                    reference = archive.load(original)
                    t = operation.Table.read(srcdir / "tables" / (doc + ".tsv"))
                    assert t.sha == reference["source"]
                    src = Source(t.literal)
                    vec = enc.encode([q["question"]])[0]
                    nodes = {k: src.windows(k, k // 10) for k in (190, 425, 5000)}
                    orders = {}
                    for k in nodes:
                        candidates = nodes[k]
                        ix = Hybrid([q["title"] + "\n" + t.literal[n.lo : n.hi] for n in candidates], enc)
                        try:
                            scores = ix.scores(q["question"], vec)
                            rank = np.argsort(-scores, kind="stable").tolist()
                            nearby = []
                            for i in rank:
                                nearby.append(i)
                                neigh = [j for j in (i - 1, i + 1) if 0 <= j < len(rank)]
                                if neigh:
                                    nearby.append(max(neigh, key=lambda j: scores[j]))
                            orders[f"flat{k}"] = (k, rank)
                            orders[f"near{k}"] = (k, list(dict.fromkeys(nearby)))
                        finally:
                            ix.db.close()
                    parents = []
                    for i in orders["flat190"][1]:
                        leaf = nodes[190][i]
                        point = (leaf.lo + leaf.hi) // 2
                        applicable = [(j, x) for j, x in enumerate(nodes[5000]) if x.lo <= point < x.hi]
                        parents.append(
                            max(applicable, key=lambda pair: min(leaf.hi, pair[1].hi) - max(leaf.lo, pair[1].lo))[0]
                        )
                    orders["smallLocatorLargeWindow"] = (5000, list(dict.fromkeys(parents)))
                    results = {}
                    for cap in (900, 5000):
                        whole = Packet(src, doc, cap)
                        atom = Node(0, len(t.literal))
                        fits = whole.full(atom, atom)
                        views = {k: pack(src, doc, nodes[w], order, cap) for k, (w, order) in orders.items()}
                        views["wholeIfFits"] = whole if fits else views["flat190"]
                        scores = {}
                        for method, p in views.items():
                            visible = packets.complete_cells(t.spans, p.spans)
                            by_program = {}
                            for who, prog in reference["programs"].items():
                                answer = operation.execute(t, prog["expression"], visible)
                                by_program[who] = dict(answer=answer["answer"], certified=answer["certificate"])
                                if method == "wholeIfFits" and fits:
                                    assert (
                                        answer["answer"] == prog["full"]["answer"]
                                        and answer["certificate"] == prog["full"]["certificate"]
                                    )
                                if cap == 900 and f"compact/{method}/900" in prog["ordinary"]:
                                    old = prog["ordinary"][f"compact/{method}/900"]
                                    assert (
                                        old["answer"] == answer["answer"]
                                        and old["certificate"] == answer["certificate"]
                                    )
                            scores[method] = dict(
                                tokens=p.used,
                                blocks=p.spans,
                                textSHA=study.qc.digest("\n\n".join(p.parts).encode()),
                                answers=by_program,
                            )
                        results[str(cap)] = dict(wholeFits=fits, methods=scores)
                    archive.store(target, dict(id=qid, originalSHA=t.sha, results=results))
                hashes[qid] = study.filehash(target)
            study.write_once(
                OUT / panel / "complete.json", dict(packets=hashes, rule=study.filehash(OUT / "lock.json"))
            )
    grade()


def grade():
    assert all((OUT / p / "complete.json").exists() for p in "AB")
    groups = defaultdict(list)
    for panel in "AB":
        known = search.POOL / panel
        keys = {q["id"]: q["answer"] for q in study.read(known / "eval/answers.json")}
        queries = {q["id"]: q for q in study.read(known / "questions.json")}
        for uid, sha in study.read(OUT / panel / "complete.json")["packets"].items():
            f = OUT / panel / (uid + ".json.gz")
            assert study.filehash(f) == sha
            r = archive.load(f)
            ref = archive.load(known / "openings" / (uid + ".json.gz"))
            for cap, g in r["results"].items():
                for who, pg in ref["programs"].items():
                    full = pg["full"]
                    all_methods = {
                        k: dict(
                            answer=v["answers"][who]["answer"],
                            certificate=v["answers"][who]["certified"],
                            tokens=v["tokens"],
                        )
                        for k, v in g["methods"].items()
                    }
                    all_methods["typed"] = dict(
                        answer=full["answer"], certificate=full["certificate"], tokens=full["wireTokens"]
                    )
                    for m, record in all_methods.items():
                        exact = score.equivalent(record["answer"], keys[uid])
                        for cohort in {"all", queries[uid]["cohort"]}:
                            groups[cap, who, cohort, m].append(
                                dict(
                                    fits=g["wholeFits"],
                                    correct=exact,
                                    supported=exact and record["certificate"],
                                    tokens=record["tokens"],
                                )
                            )
    summary = {
        "/".join(k): dict(
            n=len(v),
            wholeFits=sum(a["fits"] for a in v),
            exact=sum(a["correct"] for a in v),
            correctWithFullInputs=sum(a["supported"] for a in v),
            meanSourceTokens=mean(a["tokens"] for a in v),
        )
        for k, v in groups.items()
    }
    study.write_once(OUT / "results.json", summary)
    for k, v in summary.items():
        if "/all/" in k and k.rsplit("/", 1)[-1] in ("typed", "flat190", "flat5000", "wholeIfFits"):
            print(k, v)


if __name__ == "__main__":
    run()
