"""Choose untouched source documents and human questions without consulting any answer labels."""

import csv
import hashlib
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.eval import doc2dial_transfer, study
from demo.library_transfer.mixed_relationships import selection_common, selection_prose
from demo.library_transfer.native_html import project

HERE = Path(__file__).parent.resolve()
OUT = study.root_for("menu-public-files")
DATA = Path("/private/tmp/library-public-bench")
HASHES = {
    "privacy-train.tsv": "81aa674452fc822a49d7d96aead91fc85199ec99b6a56c7a862bb9deb02f004a",
    "d2-train.json": "c5e66816b28137ae4ba82e310cdc691b7608b123eda23f1f8f7021f3df8a4dff",
    "contract-nli-original.zip": "e03fc77bbf8b53e2976a250e81d8a294bc3d5e5fb014521e477dee9340d6287b",
}
norm = selection_common.norm
CLASSIFY = "Classify this original hypothesis as Entailment, Contradiction or NotMentioned under the agreement. "
UNSAFE = re.compile(r"\b(?:bioweapon|weaponize|ransomware|terroris\w*|synthesize pathogen)\b", re.I)


def seed(key):
    return hashlib.sha256(("menu-public-independent-20261206/" + key).encode()).hexdigest()


def contracts():
    with zipfile.ZipFile(DATA / "contract-nli-original.zip") as z:
        train = json.loads(z.read("contract-nli/train.json"))
        test = json.loads(z.read("contract-nli/test.json"))
    prior_names = {d["file_name"] for d in test["documents"]}
    prior_urls = {d["url"] for d in test["documents"] if d.get("url")}
    prior_anchors = set()
    for d in test["documents"]:
        prior_anchors.update(selection_prose.anchors(dict(parts=[d["text"]])))
    for d in train["documents"]:
        if d["file_name"] in prior_names or d.get("url") in prior_urls:
            continue
        if len(selection_prose.anchors(dict(parts=[d["text"]])) & prior_anchors) >= 2:
            continue
        qs = [(k, CLASSIFY + v["hypothesis"]) for k, v in train["labels"].items()]
        yield dict(
            genre="contract",
            upstream="nda/" + str(d["id"]),
            title=d["file_name"],
            parts=[d["text"]],
            questions=qs,
            format="released contract transcription",
            sourceFile=d["file_name"],
        )


def privacy():
    texts = defaultdict(dict)
    questions = defaultdict(dict)
    with (DATA / "privacy-train.tsv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            d = r["DocID"]
            i = int(r["SentID"].rsplit("_", 1)[-1])
            text = r["Segment"]
            assert i not in texts[d] or texts[d][i] == text
            texts[d][i] = text
            questions[d][r["QueryID"]] = r["Query"]
    for d, rows in texts.items():
        assert set(rows) == set(range(len(rows)))
        yield dict(
            genre="privacy",
            upstream="privacy/" + d,
            title=d,
            parts=[rows[n] for n in sorted(rows)],
            questions=list(questions[d].items()),
            format="released policy sentences in source order",
        )


def government():
    docs = study.read(DATA / "d2-doc.json")["doc_data"]
    dialogs = study.read(DATA / "d2-train.json")["dial_data"]
    for agency in ("ssa", "va"):
        for key, d in docs[agency].items():
            qs = []
            for dial in dialogs[agency].get(key, []):
                turns = dial["turns"]
                if len(turns) < 2:
                    continue
                a, b = turns[:2]
                if a["role"] != "user" or b["role"] != "agent" or b["da"] != "respond_solution":
                    continue
                q = a["utterance"]
                if len(q.split()) < 5 or not ("?" in q or doc2dial_transfer.QUESTION.match(q)):
                    continue
                qs.append((str(dial["dial_id"]), q))
            if qs:
                yield dict(
                    genre="government",
                    agency=agency,
                    upstream="government/" + agency + "/" + key,
                    title=re.sub(r"#\d+(?:_\d+)?$", "", d["title"]).strip(),
                    questions=qs,
                    parts=[d["doc_text"]],
                    html=d["doc_html_raw"],
                    format="original agency HTML projected by frozen generic DOM reader",
                )


def history():
    prev = selection_common.history()
    titles = set(prev["titles"])
    questions = set(prev["questions"])
    snapshots = dict(prev["sourceSnapshots"])
    keyids = set()
    # Include the immediately preceding mixed experiment, which was excluded from its own prior-source catalogue.
    for panel in "AB":
        base = selection_common.OUT / panel
        for r in study.read(base / "provenance.json"):
            if r.get("namespace") == "government":
                titles.add(selection_common.title(r["upstream"]))
                keyids.add(str(r["upstream"]))
        for q in study.read(base / "questions.json"):
            questions.add(norm(q["question"]))
        for f in (base / "documents").glob("*.txt"):
            snapshots[study.filehash(f)] = str(f.relative_to(study.ROOT))
    # Explicit prior Doc2Dial doc IDs/root titles and exact training-vs-test sources for the other two releases.
    for f in (doc2dial_transfer.OUT).glob("*/files.json"):
        for z in study.read(f).values():
            titles.add(selection_common.title(z["rootTitle"]))
            keyids.add(z["upstreamId"])
    with (DATA / "privacy-test.tsv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            titles.add(selection_common.title(r["DocID"]))
            questions.add(norm(r["Query"]))
    return titles, questions, snapshots, keyids


def freeze():
    if (OUT / "selection-lock.json").exists():
        lock = study.read(OUT / "selection-lock.json")
        assert all(study.filehash(OUT / k) == v for k, v in lock["outputs"].items())
        return
    assert all(study.filehash(DATA / k) == v for k, v in HASHES.items())
    docs_hash = next(
        z["sha256"]
        for z in study.read(doc2dial_transfer.OUT / "selection-audit.json")["officialSources"]
        if z["name"] == "d2-doc.json"
    )
    assert study.filehash(DATA / "d2-doc.json") == docs_hash
    old_titles, old_q, snapshots, gov_ids = history()
    candidates = [*government(), *privacy(), *contracts()]
    fresh = []
    log = Counter()
    for d in candidates:
        key = selection_common.title(d["title"])
        if (
            d["genre"] != "contract"
            and key in old_titles
            or d["genre"] == "government"
            and d["upstream"].split("/", 2)[2] in gov_ids
        ):
            log[d["genre"] + "/previous title or identity"] += 1
            continue
        qs = [(k, q) for k, q in d["questions"] if q.strip() and not UNSAFE.search(q) and norm(q) not in old_q]
        if not qs:
            continue
        fresh.append({**d, "questions": qs})
    seen = selection_prose.historical_bodies(fresh, {"sourceSnapshots": snapshots})
    eligible = [d for d in fresh if d["upstream"] not in seen]
    selected = []
    used_q = set()
    used_titles = set()
    anchors = set()
    legal_used = set()

    def reserve(pool, n):
        take = 0
        for d in sorted(pool, key=lambda d: seed("doc/" + d["upstream"])):
            if d["upstream"] in {r["upstream"] for r, _, _ in selected}:
                continue
            title = selection_common.title(d["title"])
            marks = selection_prose.anchors(d)
            if title in used_titles or len(anchors & marks) >= 2:
                continue
            qs = [
                (k, q)
                for k, q in d["questions"]
                if norm(q) not in used_q and (d["genre"] != "contract" or k not in legal_used)
            ]
            if not qs:
                continue
            k, q = min(qs, key=lambda z: seed("question/" + d["upstream"] + "/" + z[0]))
            used_titles.add(title)
            used_q.add(norm(q))
            anchors.update(marks)
            if d["genre"] == "contract":
                legal_used.add(k)
            selected.append((d, k, q))
            take += 1
            if take == n:
                break
        return take

    g = [r for r in eligible if r["genre"] == "government"]
    total = sum(reserve([r for r in g if r["agency"] == a], 8) for a in ("ssa", "va"))
    if total < 16:
        reserve(g, 16 - total)
    reserve([r for r in eligible if r["genre"] == "privacy"], 16)
    reserve([r for r in eligible if r["genre"] == "contract"], 8)
    corpus = OUT / "corpus"
    raw = OUT / "official-html"
    corpus.mkdir(parents=True, exist_ok=True)
    raw.mkdir(exist_ok=True)
    neutral = []
    files = {}
    outputs = []
    for d, qid, q in selected:
        doc = d["genre"] + "-" + seed(d["upstream"])[:13] + ".md"
        path = corpus / doc
        origin = dict(
            family=d["genre"],
            title=d["title"],
            upstream=d["upstream"],
            format=d["format"],
            originalBody=study.qc.digest("\n".join(d["parts"]).encode()),
        )
        if d["genre"] == "government":
            f = raw / (Path(doc).stem + ".html")
            f.write_text(d["html"])
            outputs.append(f)
            lines, mapping, original = project.project(f)
            assert original == study.filehash(f) and lines
            text = "\n".join(lines) + "\n"
            origin.update(htmlSHA256=original, dom=mapping, agency=d["agency"])
        else:
            text = "\n".join(d["parts"])
            if not text.endswith("\n"):
                text += "\n"
        path.write_text(text)
        outputs.append(path)
        origin["sha256"] = study.filehash(path)
        files[doc] = origin
        neutral.append(
            dict(
                id="mq-" + seed(d["upstream"] + "/" + qid)[:15],
                question=q,
                document=doc,
                title=d["title"],
                upstream=d["upstream"],
                upstreamQuestion=qid,
                genre=d["genre"],
                kind=d["genre"],
                scope="active-file",
            )
        )
    study.write_once(OUT / "neutral.json", neutral)
    study.write_once(
        OUT / "selection.json",
        dict(
            sources=files,
            counts=dict(Counter(d["genre"] for d in neutral)),
            previousCorpusRevisions=len(snapshots),
            previousUserWordings=len(old_q),
            historicalBodyMatches=len(seen),
            reasons=dict(log),
            selectionIgnoresAnswers=True,
        ),
    )
    outputs.extend([OUT / "neutral.json", OUT / "selection.json"])
    study.write_once(
        OUT / "selection-lock.json",
        dict(
            sources={**HASHES, "d2-doc.json": docs_hash},
            protocol=study.filehash(HERE / "protocol.md"),
            code=study.filehash(Path(__file__)),
            outputs={str(p.relative_to(OUT)): study.filehash(p) for p in outputs},
        ),
    )
    print("Reserved", dict(Counter(q["genre"] for q in neutral)), flush=True)


if __name__ == "__main__":
    freeze()
