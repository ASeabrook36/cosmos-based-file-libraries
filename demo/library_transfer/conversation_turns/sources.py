"""Select two independent mixed libraries and keep original offsets separate from the answer key."""

import hashlib
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication.selection import UNSUITABLE

CACHE = Path("/private/tmp/library-public-bench")
LOCAL = CACHE / "conversation-turns"
OUT = study.root_for("conversation-turns")
HERE = Path(__file__).resolve().parent
QA = CACHE / "qaconv-v1.1.zip"
FRIENDS = CACHE / "friendsqa-test.json"
FILES = {
    QA: ("74c6039a1fb12d1e2d7e64c97565a3a83321af206e043f76f1b38183921563db",
         "https://raw.githubusercontent.com/salesforce/QAConv/b1f140c39580dd4dadb4ecd35e9a247a90016407/dataset/QAConv-V1.1.zip"),
    FRIENDS: ("a98f24d4b04ac9f8d9468088febf304bd90eada134537277c1a425e31c0372bc",
              "https://raw.githubusercontent.com/emorynlp/FriendsQA/9ce6c98a6acf13c87d96b6811e4409b5de43bdfe/dat/friendsqa_tst.json"),
}
FAMILIES = {"enron": "email", "bc3": "email", "newsidal": "interview", "slack": "chat", "court": "court"}
SPEECH = re.compile(
    r"\b(?:according to|said|says?|saying|asked?|asks|mention(?:s|ed)?|stat(?:e|es|ed)|"
    r"describ(?:e|es|ed)|explain(?:s|ed)?|suggest(?:s|ed)?|believ(?:e|es|ed)|"
    r"think(?:s)?|thought|tell(?:s)?|told|repl(?:y|ies|ied)|wrote|writes?|recommend(?:s|ed)?|"
    r"testif(?:y|ies|ied)|argu(?:e|es|ed)|report(?:s|ed)?)\b", re.I,
)
EXCLUDE = re.compile(r"\b(?:bypass|payload|inject(?:ion)?|reverse shell|privilege escalation|detonat\w*|ammunition|explosive\w*)\b", re.I)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def key(text):
    return digest("library-source-speaker-dec07-v1/" + text)


def normalized(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def project(turns):
    pieces, offsets = [], []
    pos = 0
    for uid, name, body in turns:
        line = name + ": " + body
        offsets.append(dict(uid=uid, name=name, lo=pos, body=pos + len(name) + 2, hi=pos + len(line)))
        pieces.append(line)
        pos += len(line) + 1
    return dict(text="\n".join(pieces), turns=offsets)


def load():
    for f, (expected, _) in FILES.items():
        assert study.filehash(f) == expected
    with zipfile.ZipFile(QA) as archive:
        def read(name):
            return json.loads(archive.read("QAConv-V1.1/" + name + ".json"))
        raw, segments, questions = read("article_full"), read("article_segment"), read("tst")
    counts = Counter()
    pool, scenes = [], {}
    for q in questions:
        if q["QG"]:
            counts["machine question"] += 1
            continue
        if len(q["article_full_id"]) != 1:
            counts["multi-file human question"] += 1
            continue
        doc = q["article_full_id"][0]
        ids = [str(t["id"]) for t in segments[q["article_segment_id"]]["seg_dialog"]]
        pool.append((q["id"], q["question"], doc, doc, FAMILIES[doc.split("-")[0]], (ids, q["answers"])))
    for episode in study.read(FRIENDS)["data"]:
        doc = episode["title"]
        paragraphs = episode["paragraphs"]
        assert len(paragraphs) == 1
        par = paragraphs[0]
        scenes[doc] = [(str(t["uid"]), ", ".join(t["speakers"]), t["utterance"]) for t in par["utterances:"]]
        for q in par["qas"]:
            pool.append((q["id"], q["question"], doc, doc.rsplit("_", 1)[0], "fiction", q["answers"]))
    libraries = defaultdict(list)
    seen, used, used_text = set(), set(), set()
    for row in pool:
        qid, question, _, group, family, _ = row
        if UNSUITABLE.search(question) or EXCLUDE.search(question):
            counts["excluded subject"] += 1
            continue
        panel = "AB"[int(key("group/" + group)[:8], 16) % 2]
        libraries[panel, family].append(row)
    manifest = []
    for stage, size in (("natural", 16), ("attribution", 8)):
        for (panel, family), rows in sorted(libraries.items()):
            taken = 0
            for qid, question, doc, group, _, gold in sorted(rows, key=lambda x: key(stage + "/" + x[0])):
                if normalized(question) in seen or doc in used or (stage == "attribution" and not SPEECH.search(question)):
                    continue
                turns = scenes[doc] if family == "fiction" else [(str(t["id"]), t["speaker"], t["text"]) for t in raw[doc]]
                page = project(turns)
                sig = digest(page["text"])
                if sig in used_text:
                    continue
                used_text.add(sig)
                seen.add(normalized(question))
                used.add(doc)
                manifest.append(dict(id=qid, family=family, panel=panel, cohort=stage, original=doc, group=group,
                                     question=question, sha256=sig, size=len(turns)))
                library = LOCAL / panel
                file = "D" + key(doc)[:12]
                page["title"] = file
                study.write_once(library / "sources" / (file + ".json"), page)
                study.write_once(library / "key" / (key(qid) + ".json"), dict(gold=gold, family=family, doc=file))
                taken += 1
                if taken == size:
                    break
            counts[f"{panel}/{family}/{stage}"] = taken
    study.write_once(OUT / "selection.json", dict(
        files={f.name: {"sha256": h, "url": u} for f, (h, u) in FILES.items()},
        selected=manifest, counts=dict(counts), protocol=study.filehash(HERE / "protocol.md"),
        selector=study.filehash(Path(__file__)),
    ))
    for panel in "AB":
        questions = [dict(id=r["id"], question=r["question"], file="D" + key(r["original"])[:12])
                     for r in manifest if r["panel"] == panel]
        study.write_once(LOCAL / panel / "questions.json", questions)
    assert len(used) == len(manifest)


if __name__ == "__main__":
    load()
