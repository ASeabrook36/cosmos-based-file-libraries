"""Choose source documents and visible questions before loading their publisher answer values."""

import json
import re
import tarfile
from collections import Counter, defaultdict

from . import selection_common as c

STOP = set("the by how for this these help that which who what and benefits information financial report".split())


def pick_q(uid, wording, internal, scheme):
    return dict(upstreamQuestion=str(uid), question=wording, loc=internal, scheme=scheme)


def base(namespace, uid, title, parts, questions, split):
    return dict(namespace=namespace, upstream=str(uid), title=title, parts=parts, questions=questions, split=split)


def quality():
    groups = {}
    for s in (c.DATA / "quality-dev.jsonl").open():
        x = json.loads(s)
        if x["source"] != "Gutenberg":
            continue
        uid = str(x["article_id"])
        d = groups.setdefault(uid, base("fiction", uid, x["title"], [x["title"], x["article"]], [], "dev"))
        for q in x["questions"]:
            opts = q["options"]
            if not opts:
                continue
            wording = q["question"] + " " + "  ".join(f"({chr(65 + i)}) {v}" for i, v in enumerate(opts))
            d["questions"].append(pick_q(q["question_unique_id"], wording, q["question_unique_id"], "quality-choice"))
    return groups.values()


def papers():
    with tarfile.open(c.DATA / "qasper.tgz") as f:
        papers = json.load(f.extractfile("qasper-train-v0.3.json"))
    for uid, r in papers.items():
        parts = [r["title"], "Abstract", r["abstract"]]
        for sec in r["full_text"]:
            parts.extend([sec["section_name"] or "", *sec["paragraphs"]])
        parts.extend(x["caption"] for x in r["figures_and_tables"] if x["caption"])
        # Retain published anchored responses. The key writer reads answer values after selection.
        qs = []
        for q in r["qas"]:
            ids = [
                a["annotation_id"]
                for a in q["answers"]
                if not a["answer"]["unanswerable"]
                and a["answer"]["evidence"]
                and all(v in parts for v in a["answer"]["evidence"])
            ]
            if ids:
                qs.append(
                    pick_q(
                        q["question_id"],
                        q["question"],
                        min(ids, key=lambda a: c.order("paper-annotation", a)),
                        "qasper",
                    )
                )
        yield base("research", uid, r["title"], parts, qs, "train")


def finance():
    seen = c.read(c.R / "library-csv-finance/sources.json")
    for r in c.read(c.DATA / "tatqa.json"):
        uid = r["table"]["uid"]
        oldname = "finance-" + c.digest("library-independent-20261206-v1/finance/" + uid)[:10] + ".csv"
        if oldname in seen:
            continue
        # The release contains the entire table and its report paragraphs, with their original ordering.
        parts = [" | ".join(row) for row in r["table"]["table"]] + [x["text"] for x in r["paragraphs"]]
        qs = []
        for q in r["questions"]:
            if q["answer_from"] == "text" and q["rel_paragraphs"] and q["answer_type"] in ("span", "multi-span"):
                qs.append(pick_q(q["uid"], q["question"], list(q["rel_paragraphs"]), "tatqa-text"))
        yield base("finance", uid, "Financial statement " + uid.split("-")[0], parts, qs, "dev")


def government():
    dialogs = c.read(c.DATA / "d2-validation.json")["dial_data"]
    docs = c.read(c.DATA / "d2-doc.json")["doc_data"]
    for domain, files in docs.items():
        for uid, r in files.items():
            ds = dialogs[domain].get(uid, [])
            qs = []
            for dialogue in ds:
                for u, a in zip(dialogue["turns"], dialogue["turns"][1:], strict=False):
                    if u["role"] != "user" or a["role"] != "agent" or a["da"] != "respond_solution":
                        continue
                    text = u["utterance"]
                    if len(c.norm(text).split()) < 9 or "?" not in text:
                        continue
                    if re.search(
                        r"\b(you just|you said|what about|you mean|that mean|that case|that work|do that|"
                        r"tell me more|those|that one|this program|this benefit|do i do next)\b",
                        text,
                        re.I,
                    ):
                        continue
                    refs = [str(k["sp_id"]) for k in a["references"]]
                    if not refs or sum(len(r["spans"][i]["text_sp"].split()) for i in refs) < 12:
                        continue
                    qid = str(dialogue["dial_id"]) + ":" + str(u["turn_id"])
                    qs.append(pick_q(qid, text, [domain, dialogue["dial_id"], u["turn_id"]], "doc2dial"))
            yield base(
                "government", uid, re.sub(r"#\d+(?:_\d+)?$", "", r["title"]).strip(), [r["doc_text"]], qs, "validation"
            )


def docs(namespace):
    return list({"fiction": quality, "research": papers, "finance": finance, "government": government}[namespace]())


def material(row):
    return "\n\n".join(row["parts"])


def anchors(d):
    w = c.norm(material(d)).split()
    return {tuple(w[i : i + 20]) for i in [int(z * (len(w) - 20)) for z in (0.13, 0.38, 0.71)] if len(w) >= 20}


def historical_bodies(candidates, hist):
    wanted = defaultdict(set)
    for d in candidates:
        for anchor in anchors(d):
            wanted[anchor[0]].add(anchor)
    present = set()
    for rel in hist["sourceSnapshots"].values():
        w = c.norm((c.ROOT / rel).read_text(errors="replace")).split()
        for i, key in enumerate(w):
            if key in wanted:
                mark = tuple(w[i : i + 20])
                if mark in wanted[key]:
                    present.add(mark)
    return {d["upstream"] for d in candidates if len(anchors(d) & present) >= 2}


def select():
    lock = c.OUT / "prose-selection.json"
    if lock.is_file():
        return
    hist = c.history()
    prior_ids = set(hist["ids"])
    prior_names = set(hist["titles"])
    prior_q = set(hist["questions"])
    tables = c.read(c.OUT / "table-selection.json")["groups"]
    graph_names = {
        c.title(k)
        for rs in tables.values()
        for t in rs
        for k in c.read(c.DATA / "hybridqa-corpus" / (t["passageBlob"] + ".json"))
    }
    graph_names.update(c.title(t["title"]) for rs in tables.values() for t in rs)
    allrows = []
    available = {}
    seen = set()
    for namespace in ("fiction", "finance", "government", "research"):
        rows = []
        for d in docs(namespace):
            uid = d["upstream"]
            name = c.title(d["title"])
            if uid in prior_ids or name in prior_names or name in graph_names:
                continue
            d["questions"] = [
                q
                for q in d["questions"]
                if q["upstreamQuestion"] not in prior_ids
                and c.norm(q["question"]) not in prior_q
                and len(c.norm(q["question"]).split()) >= 5
            ]
            if not d["questions"]:
                continue
            if name in seen:
                continue
            seen.add(name)
            rows.append(d)
        candidates = sorted(rows, key=lambda d: c.order("prose-rank", d["upstream"]))[:100]
        allrows.extend(candidates)
        available[namespace] = [d["upstream"] for d in candidates]
    previous = historical_bodies(allrows, hist)
    groups = {p: [] for p in "AB"}
    count = Counter()
    # Names, long text anchors, question IDs and wording never cross panels.
    consumed_names = set()
    consumed_anchors = set()
    consumed_q = set(prior_q)
    for namespace in available:
        pool = [d for d in allrows if d["namespace"] == namespace and d["upstream"] not in previous]
        cap = min(6, len(pool) // 2)
        assert cap >= 4, (namespace, len(pool))
        target_n = 8 if namespace == "research" else cap
        for role, limit in [("question", target_n), ("distractor", 2)]:
            for panel in "AB":
                chosen = 0
                target_words = [
                    set(c.title(v["title"]).split()) - STOP for v in groups[panel] if v["namespace"] == namespace
                ]

                def rank(d, target_words=target_words, role=role, panel=panel):
                    overlap = max((len((set(c.title(d["title"]).split()) - STOP) & v) for v in target_words), default=0)
                    return (-overlap if role == "distractor" else 0, c.order("prose-" + panel, d["upstream"]))

                for d in sorted(pool, key=rank):
                    title = c.title(d["title"])
                    marks = anchors(d)
                    if title in consumed_names or len(marks & consumed_anchors) >= 2:
                        continue
                    qs = [q for q in d["questions"] if c.norm(q["question"]) not in consumed_q]
                    if not qs:
                        continue
                    q = min(qs, key=lambda q: c.order("prose-question", q["upstreamQuestion"]))
                    item = {k: v for k, v in d.items() if k not in ("parts", "questions")}
                    item.update(role=role, bodySHA256=c.digest(material(d)))
                    if role == "question":
                        item["q"] = q
                        consumed_q.add(c.norm(q["question"]))
                    groups[panel].append(item)
                    consumed_names.add(title)
                    consumed_anchors.update(marks)
                    chosen += 1
                    if chosen == limit:
                        break
                count[f"{panel}/{namespace}/{role}"] = chosen
                if role == "question":
                    assert chosen == limit, (panel, namespace, chosen, limit)
    assert all(sum(r["role"] == "question" for r in rs) >= 24 for rs in groups.values())
    c.write(
        lock,
        dict(
            historySHA256=c.digest((c.OUT / "selection-history.json").read_bytes()),
            groups=groups,
            excludedByHistoricalBodyAnchors=len(previous),
            counts=dict(count),
            sourcesInspected={k: len(v) for k, v in available.items()},
        ),
    )
    print(count, flush=True)


if __name__ == "__main__":
    select()
