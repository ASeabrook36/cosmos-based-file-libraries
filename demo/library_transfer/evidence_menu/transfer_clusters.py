"""Measure source recovery across document families and questions that share source files."""

from collections import Counter, defaultdict

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage

from . import transfer


def shared_file_clusters(question_documents):
    parents = {q: q for q in question_documents}

    def root(q):
        while parents[q] != q:
            parents[q] = parents[parents[q]]
            q = parents[q]
        return q

    owners = {}
    for q, docs in question_documents.items():
        for d in docs:
            if d in owners:
                parents[root(q)] = root(owners[d])
            else:
                owners[d] = q
    return {q: root(q) for q in question_documents}


def compare(rows, arms, groups):
    out = {}
    for arm in arms:
        clusters = defaultdict(list)
        families = defaultdict(Counter)
        for q, item in rows.items():
            delta = int(item[transfer.NOTE]) - int(item[arm])
            clusters[groups[q]].append(delta)
            families[item["genre"]][delta] += 1
        totals = np.array([sum(x) for x in clusters.values()])
        sizes = np.array([len(x) for x in clusters.values()])
        rng = np.random.default_rng(6172026)
        draws = rng.integers(len(sizes), size=(10000, len(sizes)))
        changes = 100 * totals[draws].sum(axis=1) / sizes[draws].sum(axis=1)
        out[arm] = {
            "n": len(rows),
            "wins": sum(v[1] for v in families.values()),
            "losses": sum(v[-1] for v in families.values()),
            "gainPP": round(float(100 * totals.sum() / sizes.sum()), 2),
            "sharedDocumentBootstrap95PP": [round(float(x), 2) for x in np.quantile(changes, [0.025, 0.975])],
            "families": {
                fam: {"n": v.total(), "wins": v[1], "losses": v[-1], "ties": v[0]}
                for fam, v in sorted(families.items())
            },
        }
    return out


def run():
    rows = {}
    docs = {}
    checked = {}
    matched = [
        "same_ranges_source_index",
        "multiscale_at_ranked_tokens",
        "flat_at_ranked_tokens",
        "nearby_at_ranked_tokens",
    ]
    full = ["flat", "nearby", "raw425", "raw425_neighbor", "raw_multiscale"]
    for panel in transfer.PANELS:
        oracle = ProofCoverage(panel.upper())
        out = study.root_for("menu-transfer-" + panel)
        _, views = study.verify_seal(study.root_for(panel + "-base"))
        a = out / "independent-proof-coverage.json"
        b = out / "full-budget-source-controls.json"
        checked[panel] = {p.name: study.filehash(p) for p in (a, b)}
        by_arm = study.read(a)["perQuestion"]
        controls = study.read(b)["rows"]
        index = {arm: {r["id"]: r["complete"] for r in by_arm[arm]} for arm in [transfer.NOTE, *matched]}
        index.update({arm: {r["id"]: r["independent"] for r in controls[arm]} for arm in full})
        for q, candidates in oracle.proofs.items():
            key = panel + "/" + q
            # Two independent libraries occasionally include identical originals with different local names.
            # Group by the original content, not by a filename or panel label.
            docs[key] = {study.qc.digest(oracle.texts[d].encode()) for proof in candidates for d, _, _ in proof}
            rows[key] = {"genre": views[q]["genre"], **{arm: scores[q] for arm, scores in index.items()}}
            assert docs[key] and all(s[q] is not None for s in index.values())
    clusters = shared_file_clusters(docs)
    data = {
        "source": checked,
        "scope": "All questions with an independently verified complete proof. A shared-document cluster connects "
        "questions whenever any of their sufficiently annotated alternatives use an identical original file. "
        "Bootstrap draws sample complete such clusters; model outcomes never enter this descriptive source check.",
        "questions": len(rows),
        "distinctProofSourceDocuments": len(set.union(*docs.values())),
        "sharedDocumentClusters": len(set(clusters.values())),
        "clusterSizes": sorted(Counter(clusters.values()).values(), reverse=True),
        "comparisons": compare(rows, [*matched, *full], clusters),
    }
    study.write_once(study.RECORDS / "menu-transfer-shared-document-sensitivity.json", data)
    return data


if __name__ == "__main__":
    result = run()
    print(
        result["sharedDocumentClusters"],
        result["comparisons"]["same_ranges_source_index"],
        result["comparisons"]["multiscale_at_ranked_tokens"],
    )
