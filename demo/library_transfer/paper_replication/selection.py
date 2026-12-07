"""Reserve two new source-disjoint, answerable public paper panels without any retrieval outputs."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.paper_overviews.freeze import norm, project, save, sha
from demo.library_transfer.paper_overviews.select import ARCHIVE, BASE, read
from demo.library_transfer.paper_overviews.source_repair import locate, searchable

HERE = Path(__file__).parent
OUT = BASE / "paper-section-transfer"
PANELS = {"A": "train", "B": "dev"}
STRATA = ("coordinated or comparative", "mechanism or synthesis", "inventory", "short factual")
TOPICS = {
    "translation or multilingual": r"translat|cross.ling|multiling|bilingual|low.resource",
    "dialogue or speech": r"dialog|speech|spoken|conversation|utterance|speaker",
    "retrieval or QA": r"retriev|question|answer|search engine|reading comprehension",
    "linguistic structure": r"parsing|syntactic|semantic role|dependency|tagging|gramma|morpholog|coreference",
    "information analysis": r"sentiment|opinion|classification|entity|extract|topic|event|summari|stance",
    "learning or representations": r"embedding|learning|representation|neural|pre.train|language model",
}
UNSUITABLE = re.compile(
    r"\b(?:weapon|warfare|terroris\w*|attack|ransomware|exploit|suicid\w*|malware|pathogen)\b", re.I
)


def sig(text):
    return hashlib.sha256(" ".join(re.findall(r"\w+", text.casefold())).encode()).hexdigest()


def fingerprint(lines):
    substantial = [x for x in lines[1:] if not x.startswith("#") and len(x) > 180]
    return dict(title=sig(lines[0].lstrip("# ")), body=sig(" ".join(lines)), anchors=[sig(t) for t in substantial[:2]])


def exclusions():
    old = OUT / "previous-source-fingerprints.json"
    if old.exists():
        return json.loads(old.read_text())
    # Only source libraries at known working depths. Avoid peeking at old retrieval packets or generated answers.
    roots = [
        HERE.parent / "fixture" / "corpus",
        *BASE.glob("*/corpus"),
        *BASE.glob("*/*/corpus"),
        *BASE.glob("*/*/*/corpus"),
        *Path("/private/tmp/library-public-bench/unused-draft-panels").glob("*/corpus"),
    ]
    index = {k: set() for k in ("title", "body", "anchors", "paper")}
    names = []
    for root in sorted(set(roots)):
        if OUT in root.parents:
            continue
        values = list(root.rglob("*.md"))
        names.append(dict(root=str(root), count=len(values)))
        for p in values:
            lines = p.read_text().splitlines()
            if not lines:
                continue
            f = fingerprint(lines)
            for k in ("title", "body"):
                index[k].add(f[k])
            index["anchors"].update(f["anchors"])
            index["paper"].add(p.stem)
    for f in [*BASE.glob("published/*/provenance.json"), *BASE.glob("unscoped/*/provenance.json")]:
        for x in json.loads(f.read_text())["files"].values():
            index["title"].add(sig(x["title"]))
            for k in ("sourceID", "sourceId", "id"):
                if k in x:
                    index["paper"].add(str(x[k]))
    doc = dict(roots=names, ids={k: sorted(v) for k, v in index.items()})
    save(old, doc)
    return doc


def bucket(question):
    t = question.lower()
    if re.search(r"\band\b|\bcompar(?:e|ed|ing|ison)\b|\bbetween\b|\bversus\b", t):
        return STRATA[0]
    if re.search(
        r"^why\b|^how (?:do|does|did|is|are)\b"
        r"|\b(?:main|overall|novel|novelty|limitations?|findings?|contributions?|takeaways?"
        r"|conclusions?|objective|goal|purpose)\b",
        t,
    ):
        return STRATA[1]
    if re.search(
        r"^(?:what|which|name|list)\s+(?:\w+\s+){0,4}(?:datasets|corpora|languages|methods|metrics|models"
        r"|features|tasks|results|systems|categories|baselines|approaches"
        r"|measures|experiments|sources|tools)\b",
        t,
    ):
        return STRATA[2]
    return STRATA[3] if len(t.split()) <= 14 else None


def target(a):
    e = a["answer"]
    if e["unanswerable"]:
        return None
    if e["yes_no"] is not None:
        return ["Yes" if e["yes_no"] else "No"]
    return [norm(t) for t in e["extractive_spans"]] or ([norm(e["free_form_answer"])] if e["free_form_answer"] else [])


def annotate(paper, q):
    lines = project(paper)
    lookup = defaultdict(list)
    for i, s in enumerate(lines, 1):
        lookup[re.sub(r"^#{1,6} ", "", s)].append(i)
    body, offsets = searchable(lines)
    keys = []
    for a in q["answers"]:
        v = locate(a, lines, lookup, body, offsets)
        v["target"] = target(a)
        keys.append(v)
    first = next((v for v in keys if v["target"]), None)
    canonical = [v for v in keys if first and v["target"] and sorted(v["target"]) == sorted(first["target"])]
    return lines, keys, canonical


def main():
    OUT.mkdir(exist_ok=True)
    old = exclusions()
    seen = {k: set(v) for k, v in old["ids"].items()}
    locked = []
    for panel, split in PANELS.items():
        docs = read(split)
        pool = defaultdict(lambda: defaultdict(list))
        c = Counter()
        fingerprints = {}
        for pid, p in docs.items():
            lines = project(p)
            fp = fingerprint(lines)
            fingerprints[pid] = fp
            c["rawPapers"] += 1
            c["rawQuestions"] += len(p["qas"])
            if (
                pid in seen["paper"]
                or any(fp[k] in seen[k] for k in ("title", "body"))
                or set(fp["anchors"]) & seen["anchors"]
            ):
                c["previouslyUsedPaper"] += 1
                continue
            if UNSUITABLE.search(p["title"] + " " + p["abstract"]):
                c["outsideSelectedTopics"] += 1
                continue
            topic = next((t for t, pat in TOPICS.items() if re.search(pat, p["title"], re.I)), "other original topic")
            for q in p["qas"]:
                cat = bucket(q["question"])
                if not cat or UNSUITABLE.search(q["question"]):
                    continue
                pool[cat][topic].append((sig("paper replication 2026 first unobserved " + q["question_id"]), pid, q))
        chosen = []
        gold = {}
        aux = {}
        out = OUT / panel
        corpus = out / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        native = []
        for cat in STRATA:
            bytopic = {k: sorted(v) for k, v in pool[cat].items()}
            order = sorted(bytopic, key=lambda k: sig("qasper panel " + panel + " " + cat + " " + k))
            c[cat + " candidates"] = sum(len(v) for v in bytopic.values())
            taken = 0
            while taken < 8 and any(bytopic.values()):
                for topic in order:
                    if taken >= 8 or not bytopic[topic]:
                        continue
                    _, pid, q = bytopic[topic].pop(0)
                    fp = fingerprints[pid]
                    if (
                        pid in seen["paper"]
                        or any(fp[k] in seen[k] for k in ("title", "body"))
                        or set(fp["anchors"]) & seen["anchors"]
                    ):
                        c["previouslySelectedOrDuplicate"] += 1
                        continue
                    p = docs[pid]
                    lines, anns, canon = annotate(p, q)
                    if not any(z["eligible"]["highlights"] for z in canon):
                        c["noCanonicalCompleteTextProof"] += 1
                        continue
                    for k in ("title", "body"):
                        seen[k].add(fp[k])
                    seen["anchors"].update(fp["anchors"])
                    seen["paper"].add(pid)
                    taken += 1
                    qid = q["question_id"]
                    doc = pid + ".md"
                    text = "\n".join(lines) + "\n"
                    f = corpus / doc
                    if f.exists():
                        assert f.read_text() == text
                    else:
                        f.write_text(text)
                    roll = dict(
                        question=q["question"],
                        id=qid,
                        paper=pid,
                        title=p["title"],
                        topic=topic,
                        stratum=cat,
                        sourceSplit=split,
                    )
                    chosen.append(roll)
                    gold[qid] = canon
                    aux[qid] = dict(annotations=anns, rawAnnotations=q["answers"], fingerprints=fp, sourceSHA256=sha(f))
                    options = []
                    for a in anns:
                        if a["target"] and a["target"] not in options:
                            options.append(a["target"])
                    public = " | ".join(" / ".join(x) for x in options)
                    text = (
                        "Answer the original user question completely. Published positive alternatives: "
                        + public
                        + ". "
                    )
                    text += "Accept any complete, substantively correct alternative supported by the paper. "
                    text += "Do not require combining distinct annotators’ alternatives or optional extra details."
                    native.append(
                        dict(
                            id=qid,
                            question=q["question"],
                            genre=topic,
                            kind=cat,
                            answer=public,
                            facts=[dict(text=text)],
                        )
                    )
            c[cat + " selected"] = taken
        save(out / "selection.json", chosen)
        save(out / "crossline-source-key.json", gold)
        save(out / "source-annotations.json", aux)
        save(out / "gold.json", native)
        save(out / "candidate-counts.json", c)
        locked.append(
            dict(
                panel=panel,
                questions=len(chosen),
                files={
                    x: sha(out / x)
                    for x in (
                        "selection.json",
                        "crossline-source-key.json",
                        "source-annotations.json",
                        "gold.json",
                        "candidate-counts.json",
                    )
                },
                corpus={v["paper"] + ".md": sha(corpus / (v["paper"] + ".md")) for v in chosen},
            )
        )
    save(
        OUT / "selection-lock.json",
        dict(
            protocol=sha(HERE / "protocol.md"),
            code=sha(HERE / "selection.py"),
            archive=sha(ARCHIVE),
            exclusions=sha(OUT / "previous-source-fingerprints.json"),
            panels=locked,
        ),
    )
    print([(x["panel"], x["questions"]) for x in locked])


if __name__ == "__main__":
    main()
