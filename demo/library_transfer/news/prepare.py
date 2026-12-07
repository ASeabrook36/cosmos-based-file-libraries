"""Partition the public news archive by URL before sampling any cross-article questions."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

SOURCE_SHA = "20b61b5ab84de84a927420c5d265b7ec8d859ae49980699958a787ade9e4d28f"
TASK_SHA = "03cfb4926461f868684903aadc8024447bdda5bb3f6804741424cce338515bff"
REV = "71ac0d0bd1f951d2d6b70311f7d2ae404e1ffa82"
OMIT = re.compile(
    r"\b(?:weapons?|bombs?|terroris\w*|assassinat\w*|shootings?|bioweapons?|malware|phishing|exploits?|massacres?|attacks?)\b",
    re.I,
)


def sha(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def save(p, obj):
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    if p.exists() and p.read_bytes() != data:
        raise ValueError(f"Sealed data changed at {p}")
    p.write_bytes(data)


def project(article):
    title = article["title"].strip()
    fields = [title, article["source"], article["published_at"]]
    if article.get("author"):
        fields.append(article["author"])
    body = article["body"]
    # Preserve paragraph boundaries and original sentence text. Long one-line news paragraphs can be searched in parts.
    lines = ["# " + title, " | ".join(fields[1:]), ""]
    for para in body.splitlines():
        if para.strip():
            lines.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[\"“'‘(A-Z0-9])", para.strip()) if s.strip())
            lines.append("")
    return lines


def locate(fact, body):
    # Locate faithful original fact sentences after harmless whitespace normalization.
    target = " ".join(fact.split())
    if not target:
        return None
    for start in range(3, len(body)):
        for end in range(start, min(len(body), start + 10)):
            joined = " ".join(" ".join(body[start : end + 1]).split())
            if target in joined:
                return start + 1, end + 1
            if len(joined) > len(target) + len(body[start]) + 250:
                break
    return None


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("articles", "questions", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    a = c.parse_args()
    if sha(a.articles.read_bytes()) != SOURCE_SHA or sha(a.questions.read_bytes()) != TASK_SHA:
        raise ValueError("Unexpected public archive")
    articles = json.loads(a.articles.read_bytes())
    tasks = json.loads(a.questions.read_bytes())
    priority = {"inference_query": 0, "temporal_query": 1, "comparison_query": 2}
    ordered = sorted(
        tasks, key=lambda t: (priority.get(t["question_type"], 3), sha("library-news-question-v1/" + t["query"]))
    )
    for panel in ("A", "B"):
        fixture = a.out / panel
        corpus = fixture / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        manifest = {}
        docs = {}
        names = {}
        for r in articles:
            url = r["url"]
            if ("AB"[int(sha("library-news-library-v1/" + url), 16) % 2]) != panel:
                continue
            fn = "report-" + sha(url)[:11] + ".md"
            names[url] = fn
            docs[url] = project(r)
            b = ("\n".join(docs[url]) + "\n").encode()
            p = corpus / fn
            if p.exists() and p.read_bytes() != b:
                raise ValueError(fn)
            p.write_bytes(b)
            manifest[fn] = {k: r.get(k) for k in ("title", "author", "source", "url", "published_at", "category")}
        used = set()
        counts = Counter()
        gold = []
        eligible = Counter()
        for q in ordered:
            typ = q["question_type"].removesuffix("_query")
            ev = q["evidence_list"]
            urls = {v["url"] for v in ev}
            if (
                typ not in {"inference", "comparison", "temporal"}
                or len(urls) < 2
                or not urls <= names.keys()
                or OMIT.search(q["query"])
            ):
                continue
            eligible[typ] += 1
            if counts[typ] >= 12 or urls & used:
                continue
            support = []
            facts = []
            for v in ev:
                found = locate(v["fact"], docs[v["url"]])
                if found:
                    lo, hi = found
                    support.append(
                        dict(document=names[v["url"]], start_line=lo, end_line=hi, quote=" ".join(v["fact"].split()))
                    )
                facts.append(v["fact"])
            # The visible task is unchanged. Its reference requires a source-grounded multi-article answer.
            text = q["answer"] + ". Establish the parts of the question from the corresponding news reports."
            gold.append(
                dict(
                    id="N" + sha(q["query"])[:15],
                    question=q["query"],
                    genre=typ,
                    kind=typ,
                    answer=q["answer"]
                    + "\nPublisher evidence for the requested claims:\n"
                    + "\n".join(f"{v['source']}, {v['published_at']}, {v['title']} — {v['fact']}" for v in ev),
                    facts=[dict(text=text, evidence=support if len(support) == len(ev) else [])],
                    requiredDocuments=sorted(names[u] for u in urls),
                    publisherEvidence=facts,
                    locatedEvidence=len(support),
                    annotatedEvidence=len(ev),
                )
            )
            counts[typ] += 1
            used.update(urls)
        if not all(counts[k] == 12 for k in ("inference", "comparison", "temporal")):
            raise ValueError(f"Insufficient source-disjoint questions {panel}: {counts}")
        save(
            fixture / "provenance.json",
            dict(
                revision=REV,
                sourceSHA256=SOURCE_SHA,
                taskSHA256=TASK_SHA,
                files=manifest,
                eligible=eligible,
                selected=counts,
            ),
        )
        save(fixture / "gold.json", gold)
        save(fixture / "questions.json", [{k: q[k] for k in ("id", "question")} for q in gold])
        print(
            panel,
            len(names),
            len(gold),
            dict(eligible),
            sum(q["locatedEvidence"] == q["annotatedEvidence"] for q in gold),
        )


if __name__ == "__main__":
    main()
