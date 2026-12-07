"""Select original technical support questions, bind annotations and project only visible, source-verified headings."""

import bisect
import gzip
import json
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from lxml import html

from demo.library_transfer.eval import doc2dial_transfer as prior
from demo.library_transfer.eval import study

OUT = study.root_for("techqa-direct-sections")
CACHE = prior.CACHE / "techqa-original"
SALT = "ibm-original-heading-transfer-20261206-v1/"
SECURITY = re.compile(
    r"\b(?:cve[- ]\d|vulnerabilit\w*|exploits?\b|shellcode|buffer overflow|remote code execution|"
    r"privilege escalation|penetration test\w*|cross.site scripting|sql injection|security bulletin|"
    r"command injection|arbitrary code execution|exploit development|proof.of.concept attack)",
    re.I,
)
HEAD = re.compile(r"h[1-6]$")


def order(s):
    return study.qc.digest((SALT + s).encode())


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).split()).casefold()


def titlekey(s):
    return " ".join(prior.words(s))


def question(q):
    parts = [s for s in (q["QUESTION_TITLE"], q["QUESTION_TEXT"]) if s.strip()]
    # Preserve both public fields and all their words, even if IBM recorded identical title and body.
    return "\n\n".join(parts)


def project(raw):
    body = raw["text"]
    doc = html.fromstring(raw["content"] or "<div></div>")
    tags = defaultdict(list)
    original_headings = []
    for node in doc.iter():
        if not isinstance(node.tag, str) or not HEAD.fullmatch(node.tag):
            continue
        label = " ".join("".join(node.itertext()).split())
        if label:
            z = dict(tag=node.tag, label=label, xpath=node.getroottree().getpath(node))
            tags[norm(label)].append(z)
            original_headings.append(z)
    plain = defaultdict(list)
    idx = 0
    for line in body.splitlines(keepends=True):
        if key := norm(line):
            plain[key].append(idx)
        idx += len(line)
    marks = {}
    for key, nodes in tags.items():
        if len(plain[key]) == len(nodes):
            for pos, detail in zip(plain[key], nodes, strict=True):
                marks[pos] = detail
    # Nested/duplicate markup may repeat text. Every accepted mark must follow the order in the original HTML.
    matched = sorted(marks.items())
    sequence = {n["xpath"]: i for i, n in enumerate(original_headings)}
    o = [sequence[z["xpath"]] for _, z in matched]
    if o != sorted(o):
        subsequences = SequenceMatcher(a=sorted(o), b=o, autojunk=False).get_matching_blocks()
        keep = {j for block in subsequences for j in range(block.b, block.b + block.size)}
        matched = [v for j, v in enumerate(matched) if j in keep]
    title = "# " + " ".join(raw["title"].split()) + "\n"
    parts = [title]
    entries = []
    start = 0
    for pos, z in matched:
        mark = "#" * int(z["tag"][1:]) + " "
        parts.extend((body[start:pos], mark))
        entries.append(dict(bodyOffset=pos, inserted=mark, **z))
        start = pos
    parts.append(body[start:])
    return "".join(parts), entries, len(original_headings), len(title)


def witness(raw, q, mapped, marks, prefix):
    lo, hi = int(q["START_OFFSET"]), int(q["END_OFFSET"])
    assert 0 <= lo < hi <= len(raw["text"]) and raw["text"][lo:hi] == q["ANSWER"]
    positions = [r["bodyOffset"] for r in marks]
    counts = [prefix]
    for r in marks:
        counts.append(counts[-1] + len(r["inserted"]))
    found = []
    for match in re.finditer(r"\S+", raw["text"][lo:hi]):
        a, b = lo + match.start(), lo + match.end()
        x = a + counts[bisect.bisect_right(positions, a)]
        y = b + counts[bisect.bisect_left(positions, b)]
        assert mapped[x:y] == raw["text"][a:b] == match.group()
        found.append([x, y, a, b])
    assert found
    return found


def prior_inputs():
    ids, titles, questions = set(), set(), set()
    for path in prior.tracked_paths("**/gold.json"):
        if path.is_relative_to(OUT):
            continue
        data = study.read(path)
        if isinstance(data, list):
            for q in data:
                if isinstance(q, dict) and isinstance(q.get("question"), str):
                    questions.add(norm(q["question"]))
    for path in prior.tracked_paths("**/corpus/*.md") + prior.tracked_paths("**/corpus/*.txt"):
        if path.is_relative_to(OUT):
            continue
        ids.add(path.stem)
        with path.open(errors="replace") as f:
            top = next((line[2:].strip() for line in f if line.startswith("# ")), "")
        if top:
            titles.add(titlekey(top))
    return ids, titles, questions


def write_binary(path, data):
    if path.exists():
        assert path.read_bytes() == data
    else:
        path.write_bytes(data)


def run():
    existing = OUT / "selection-lock.json"
    if existing.exists():
        assert all(study.filehash(OUT / n) == h for n, h in study.read(existing)["files"].items())
        print("Verified", study.filehash(existing), flush=True)
        return
    manifest = study.read(prior.CACHE / "techqa-original-tree.json")
    release = next(m for m in manifest if m["path"] == "TechQA.tar.gz")["lfs"]
    assert release["oid"] == "6b094ef9a69718f727ce8d7e15c4d961e51032cefaa952e0d6af9d176d7ba118"
    source = CACHE / "training_dev_technotes.json"
    docs = study.read(source)
    historical_ids, historical_titles, historical_questions = prior_inputs()
    retained = []
    hashes = {}
    titles = set(historical_titles)
    seen = set(historical_ids)
    bodies = set()
    qseen = set(historical_questions)
    counts = Counter()
    processed = {}

    def eligible_doc(key):
        if key not in processed:
            z = docs[key]
            processed[key] = bool(
                z["text"].strip() and z["title"].strip() and not SECURITY.search(z["title"] + z["text"])
            )
            hashes[key] = study.qc.digest(z["text"].encode())
        return processed[key]

    def add(key):
        t = titlekey(docs[key]["title"])
        if key in seen or t in titles or hashes[key] in bodies:
            return False
        seen.add(key)
        titles.add(t)
        bodies.add(hashes[key])
        return True

    selected = {p: [] for p in "AB"}
    for panel, split in [("A", "training"), ("B", "dev")]:
        qs = study.read(CACHE / f"{split}_Q_A.json")
        population = defaultdict(list)
        for q in qs:
            if q["ANSWERABLE"] != "Y":
                counts[panel + "/officiallyUnanswerable"] += 1
                continue
            key = q["DOCUMENT"]
            if key not in docs or key not in q["DOC_IDS"]:
                counts[panel + "/notInOfficialCandidates"] += 1
                continue
            body = docs[key]["text"]
            if body[int(q["START_OFFSET"]) : int(q["END_OFFSET"])] != q["ANSWER"]:
                counts[panel + "/upstreamOffsetMismatch"] += 1
                continue
            if not eligible_doc(key) or SECURITY.search(question(q)):
                counts[panel + "/outsideRoutineProductSupport"] += 1
                continue
            if norm(question(q)) in qseen:
                counts[panel + "/previousQuestion"] += 1
                continue
            population[key].append(q)
        counts[panel + "/eligibleDistinctNotesBeforeCrossSplitCheck"] = len(population)
        for key in sorted(population, key=lambda k: order("target/" + split + "/" + k)):
            qs_for_key = [q for q in population[key] if norm(question(q)) not in qseen]
            if not qs_for_key or not add(key):
                counts[panel + "/priorOrDuplicateTargetExamined"] += 1
                continue
            q = min(qs_for_key, key=lambda v: order("question/" + v["QUESTION_ID"]))
            qseen.add(norm(question(q)))
            selected[panel].append((key, q, None))
            if len(selected[panel]) == 24:
                break
        assert len(selected[panel]) == 24
    for p in "AB":
        for _, q, _ in list(selected[p]):
            count = 0
            candidates = sorted(set(q["DOC_IDS"]), key=lambda k: order("distractor/" + q["QUESTION_ID"] + "/" + k))
            for key in candidates:
                if key not in docs or not eligible_doc(key) or not add(key):
                    continue
                count += 1
                selected[p].append((key, None, q["QUESTION_ID"]))
                if count == 2:
                    break
            counts[p + "/candidateDistractorsMissing"] += 2 - count
    for p in "AB":
        base = OUT / p
        corpus = base / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        meta, proof, qs, raw_docs = {}, [], [], {}
        for key, q, negative_for in selected[p]:
            z = docs[key]
            file = key + ".md"
            assert Path(file).name == file
            surface, marks, n, prefix = project(z)
            write_binary(corpus / file, surface.encode())
            raw_docs[key] = z
            meta[file] = dict(
                upstreamId=key,
                title=z["title"],
                originalProduct=z["metadata"].get("productName"),
                bodySHA256=hashes[key],
                htmlSHA256=study.qc.digest(z["content"].encode()),
                surfaceSHA256=study.filehash(corpus / file),
                officialHTMLHeadings=n,
                verifiedHeadings=marks,
                titlePrefixChars=prefix,
                role="question" if q else "original candidate distractor",
                distractorFor=negative_for,
            )
            if q:
                qid = "T" + order("opaque/" + q["QUESTION_ID"])[:16]
                qs.append(dict(id=qid, question=question(q), sourceDocument=file, upstream=q["QUESTION_ID"]))
                proof.append(dict(id=qid, document=file, gold=q, witness=witness(z, q, surface, marks, prefix)))
        for name, v in [("files", meta), ("questions", qs), ("proof", proof)]:
            study.write_once(base / (name + ".json"), v)
        write_binary(base / "original-technotes.json.gz", gzip.compress(json.dumps(raw_docs).encode(), mtime=0))
        retained.extend(sorted(corpus.glob("*.md")))
        retained += [base / s for s in ("files.json", "questions.json", "proof.json", "original-technotes.json.gz")]
    for name in ("README.txt", "CDLA-Permissive-v1.0.pdf"):
        path = OUT / ("IBM-" + name)
        shutil.copyfile(CACHE / name, path)
        retained.append(path)
    audit = dict(
        archive=release,
        publisherRevision="60437bc79ab217679682217598a3693cab78365b",
        sourceMembers={n: study.filehash(CACHE / n) for n in ("training_Q_A.json", "dev_Q_A.json", source.name)},
        previousFilenameStems=len(historical_ids),
        previousPublicTitles=len(historical_titles),
        previousQuestions=len(historical_questions),
        exclusions=counts,
        note="The public training and development release has 28,482 notes. Each chosen target and hard negative is "
        "preserved in full. Original excerpts remain aligned to official detagged-body character offsets.",
    )
    study.write_once(OUT / "selection-audit.json", audit)
    retained.extend([OUT / "selection-audit.json", OUT / "protocol.md"])
    study.write_once(
        existing,
        dict(
            program=study.filehash(Path(__file__)), files={str(p.relative_to(OUT)): study.filehash(p) for p in retained}
        ),
    )
    print(counts, study.filehash(existing), flush=True)


if __name__ == "__main__":
    run()
