"""Select original wording only. This stage never reads answer annotations or retrieval outcomes."""

import hashlib
import json
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path("records/library-transfer-20261206")
OUT = BASE / "paper-overviews"
ARCHIVE = Path("/private/tmp/library-public-bench/qasper.tgz")
BROAD = {
    "paper contribution": "79a28839 2a6469f8",
    "findings or method synthesis": "14c0328e 2a859e80 2fea3c95 352c081c 4266aacb 5ea87432 642c4704 97dac709 99d7bef0 a85c2510 d5ff8fc4 e0206772 114934e1 97d1ac71 f85f2a53",
    "limitations or future work": "182b6d77 28585841 a9b10e3d c82e945b c8b9b962 58ee0cbf 8d074aab b0d66760",
}
BROAD = {p: cat for cat, text in BROAD.items() for p in text.split()}
CATEGORIES = {
    "data or languages": r"datasets|data sets|languages|corpora",
    "comparisons or metrics": r"baselines|baseline (?:models|systems|methods|approaches|and classification systems)|metrics|evaluation measures",
    "tasks or techniques": r"tasks|experiments|tasks and datasets|features|techniques",
}
PAT = {
    k: re.compile(r"^(?:what|which) (?:other |different |evaluation |downstream |specific )?(?:" + v + r")\b", re.I)
    for k, v in CATEGORIES.items()
}
EXCLUDE = set()


def h(t):
    return hashlib.sha256(t.encode()).hexdigest()


def read(s):
    with tarfile.open(ARCHIVE) as t:
        return json.load(t.extractfile(f"qasper-{s}-v0.3.json"))


def select():
    titles = set()
    ids = set()
    for p in [*(BASE / "published").glob("*/provenance.json"), *(BASE / "unscoped").glob("*/provenance.json")]:
        for x in json.loads(p.read_text())["files"].values():
            titles.add(x["title"].strip().casefold())
            ids.add(x["upstreamId"])
    for root in [BASE / "unscoped-fixture" / "corpus", Path("demo/library_transfer/fixture/corpus")]:
        for p in root.rglob("*.md"):
            titles.add(p.read_text().splitlines()[0].strip("# ").casefold())
    picks, counts, rejected = [], {}, []
    seen = set()
    for split in ["train", "dev"]:
        candidates = defaultdict(list)
        papers = read(split)
        cnt = Counter(papers=len(papers))
        for pid, paper in papers.items():
            for q in paper["qas"]:
                cnt["allQuestions"] += 1
                short = q["question_id"][:8]
                question = q["question"].strip()
                cat = BROAD.get(short) or next((k for k, pat in PAT.items() if pat.search(question)), None)
                if not cat:
                    continue
                if pid in ids or paper["title"].strip().casefold() in titles:
                    cnt["previouslyUsedOrDistractor"] += 1
                    continue
                if short in EXCLUDE:
                    rejected.append(
                        dict(id=q["question_id"], reason="question-only eligibility review", question=question)
                    )
                    continue
                candidates[cat].append(
                    dict(
                        id=q["question_id"],
                        paper=pid,
                        split=split,
                        category=cat,
                        question=question,
                        title=paper["title"],
                        paperRead=q["paper_read"],
                    )
                )
        for cat in [*dict.fromkeys(BROAD.values()), *CATEGORIES]:
            rows = sorted(candidates[cat], key=lambda r: h("overview-20261206:" + r["id"]))
            cnt[cat + "Candidates"] = len(rows)
            limit = 10 if cat in CATEGORIES else len(rows)
            chosen = 0
            for row in rows:
                if row["paper"] in seen:
                    continue
                if chosen >= limit:
                    break
                picks.append(row)
                seen.add(row["paper"])
                chosen += 1
        counts[split] = cnt
    return dict(questions=picks, counts=counts, questionReviewExclusions=rejected)


if __name__ == "__main__":
    x = select()
    print(json.dumps(x["counts"], indent=2))
    for r in x["questions"]:
        print(r["split"], r["id"][:8], r["category"], r["question"])
