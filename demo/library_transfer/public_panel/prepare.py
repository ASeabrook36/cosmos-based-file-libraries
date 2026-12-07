"""Project original documents and independently authored questions into disjoint test libraries."""

import argparse
import hashlib
import json
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

FILES = {
    "qasper.tgz": "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz",
    "tatqa.json": "https://raw.githubusercontent.com/NExTplusplus/TAT-QA/master/dataset_raw/tatqa_dataset_dev.json",
    "quality-dev.jsonl": "https://raw.githubusercontent.com/nyu-mll/quality/main/data/v1.0.1/QuALITY.v1.0.1.htmlstripped.dev",
    "SQuAD.json": "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json",
    "d2-doc.json": "https://raw.githubusercontent.com/doc2dial/sharedtask-dialdoc2021/master/data/doc2dial/v1.0.1/doc2dial_doc.json",
    "d2-validation.json": "https://raw.githubusercontent.com/doc2dial/sharedtask-dialdoc2021/master/data/doc2dial/v1.0.1/doc2dial_dial_validation.json",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def order(prefix, ident):
    return sha(("library-independent-20261206-v1/" + prefix + "/" + str(ident)).encode())


def norm(s):
    return " ".join(str(s).split())


def save(path, obj):
    content = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text() != content:
        raise ValueError(f"Sealed file changed: {path}")
    path.write_text(content)


def read(p, name):
    return json.loads((p / name).read_bytes())


def entry(id_, question, answer, kind, spans=()):
    return (str(id_), norm(question), norm(answer), kind, tuple(spans))


def papers(p):
    with tarfile.open(p / "qasper.tgz") as f:
        papers = json.load(f.extractfile("qasper-dev-v0.3.json"))
    for doc, x in papers.items():
        lines = ["# " + norm(x["title"]), "## Abstract", norm(x["abstract"])]
        for sec in x["full_text"]:
            if sec["section_name"]:
                lines.append("## " + norm(sec["section_name"]))
            lines.extend(norm(t) for t in sec["paragraphs"] if norm(t))
        lookup = {norm(t): i for i, t in enumerate(lines, 1)}
        qs = []
        for q in x["qas"]:
            for ann in q["answers"]:
                a = ann["answer"]
                ev = [norm(t) for t in a["evidence"]]
                if not ev or a["unanswerable"] or not all(t in lookup for t in ev):
                    continue
                ans = a["free_form_answer"] or ", ".join(a["extractive_spans"])
                if not ans and a["yes_no"] is not None:
                    ans = "Yes" if a["yes_no"] else "No"
                if ans and not re.search(r"\b(?:FIGREF|TABREF|BIBREF)\d+", ans):
                    qs.append(
                        entry(q["question_id"], q["question"], ans, "paper comprehension", [lookup[t] for t in ev])
                    )
                    break
        yield "research", doc, x["title"], lines, qs


def finance(p):
    for x in read(p, "tatqa.json"):
        doc = x["table"]["uid"]
        title = "Financial statement " + doc.split("-")[0]
        lines = ["# " + title] + ["| " + " | ".join(norm(t) for t in row) + " |" for row in x["table"]["table"]]
        lines += [norm(t["text"]) for t in x["paragraphs"]]
        qs = []
        for q in x["questions"]:
            a = q["answer"]
            ans = ", ".join(map(str, a)) if isinstance(a, list) else str(a)
            if q["scale"] and q["scale"].lower() not in ans.lower():
                ans += " " + q["scale"]
            if ans.strip():
                qs.append(entry(q["uid"], q["question"], ans, q["answer_type"]))
        yield "finance", doc, title, lines, qs


def fiction(p):
    docs = {}
    with (p / "quality-dev.jsonl").open() as f:
        for line in f:
            x = json.loads(line)
            if x["source"] != "Gutenberg":
                continue
            doc = x["article_id"]
            title = norm(x["title"])
            lines = ["# " + title] + [norm(block) for block in re.split(r"\n\s*\n", x["article"]) if norm(block)]
            if doc not in docs:
                docs[doc] = (title, lines, [])
            for q in x["questions"]:
                label = q.get("gold_label")
                if label not in range(1, len(q["options"]) + 1):
                    continue
                opts = "  ".join(f"({chr(65 + i)}) {s}" for i, s in enumerate(q["options"]))
                docs[doc][2].append(
                    entry(
                        q["question_unique_id"],
                        q["question"] + " " + opts,
                        q["options"][label - 1],
                        "literary multiple choice",
                    )
                )
    for doc, (title, lines, qs) in docs.items():
        yield "fiction", doc, title, lines, qs


def encyclopedias(p):
    for x in read(p, "SQuAD.json")["data"]:
        title = x["title"].replace("_", " ")
        lines = ["# " + title]
        qs = []
        for para in x["paragraphs"]:
            lines.append(norm(para["context"]))
            for q in para["qas"]:
                answers = [norm(a["text"]) for a in q["answers"] if norm(a["text"]) in lines[-1]]
                if answers:
                    qs.append(
                        entry(
                            q["id"],
                            q["question"],
                            Counter(answers).most_common(1)[0][0],
                            "encyclopedia fact",
                            [len(lines)],
                        )
                    )
        yield "encyclopedia", x["title"], title, lines, qs


def gov(p):
    documents = read(p, "d2-doc.json")["doc_data"]
    dialogues = read(p, "d2-validation.json")["dial_data"]
    for domain in ("dmv", "studentaid"):
        for doc, ds in dialogues[domain].items():
            x = documents[domain][doc]
            title = re.sub(r"#\d+(?:_\d+)?$", "", x["title"]).strip()
            lines = ["# " + title]
            lookup = {}
            for s in sorted(x["spans"].values(), key=lambda s: (s["start_sp"], s["end_sp"])):
                txt = norm(s["text_sp"])
                if not txt:
                    continue
                tag = s["tag"]
                lines.append(("#" * min(5, int(tag[1])) + " " if re.fullmatch(r"h[1-6]", tag) else "") + txt)
                lookup[str(s["id_sp"])] = len(lines)
            qs = []
            for dia in ds:
                if len(dia["turns"]) < 2:
                    continue
                user, agent = dia["turns"][:2]
                ids = [str(r["sp_id"]) for r in agent["references"]]
                if (
                    user["role"] == "user"
                    and agent["role"] == "agent"
                    and agent["da"] == "respond_solution"
                    and ids
                    and all(i in lookup for i in ids)
                ):
                    qs.append(
                        entry(
                            dia["dial_id"],
                            user["utterance"],
                            agent["utterance"],
                            "public service",
                            [lookup[i] for i in ids],
                        )
                    )
            yield domain, doc, title, lines, qs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    groups = defaultdict(list)
    for produce in (papers, finance, fiction, encyclopedias, gov):
        for genre, doc, title, lines, questions in produce(args.downloads):
            qq = {}
            for item in sorted(questions, key=lambda r: order("question", r[0])):
                qq.setdefault(item[1].casefold(), item)
            if len(qq) >= 2 and 75 <= len(" ".join(lines).split()) <= 22000:
                groups[genre].append((str(doc), norm(title), lines, list(qq.values())[:2]))
    input_hashes = {f: {"url": url, "sha256": sha((args.downloads / f).read_bytes())} for f, url in FILES.items()}
    for i, panel in enumerate("ABC"):
        root = args.output / panel
        corpus = root / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        manifest = {}
        gold = []
        for genre, docs in sorted(groups.items()):
            selected = sorted(docs, key=lambda x: order(genre, x[0]))[4 * i : 4 * (i + 1)]
            assert len(selected) == 4, (genre, len(docs))
            for doc, title, lines, qs in selected:
                name = genre + "-" + order(genre, doc)[:10] + ".md"
                raw = ("\n".join(lines) + "\n").encode()
                source = corpus / name
                if source.exists() and source.read_bytes() != raw:
                    raise RuntimeError(source)
                source.write_bytes(raw)
                manifest[name] = {"upstreamId": doc, "title": title, "sha256": sha(raw)}
                for qid, q, answer, kind, coordinates in qs:
                    key = genre + "-" + order("question", qid)[:12]
                    support = [{"document": name, "start_line": n, "end_line": n} for n in coordinates]
                    gold.append(
                        {
                            "id": key,
                            "question": f"Source: {title}. {q}",
                            "genre": genre,
                            "kind": kind,
                            "answer": answer,
                            "facts": [{"text": answer, "evidence": support}],
                            "upstreamQuestion": qid,
                            "coordinateCoverageAvailable": bool(support),
                        }
                    )
        assert len(gold) == 48 and len(manifest) == 24
        save(root / "gold.json", gold)
        save(
            root / "provenance.json",
            {
                "inputs": input_hashes,
                "files": manifest,
                "generatorSHA256": sha(Path(__file__).read_bytes()),
                "protocolSHA256": sha(Path(__file__).with_name("protocol.md").read_bytes()),
            },
        )
        print(
            panel,
            len(manifest),
            "documents,",
            len(gold),
            "questions",
            sum(p.stat().st_size for p in corpus.iterdir()),
            "source bytes",
        )


if __name__ == "__main__":
    main()
