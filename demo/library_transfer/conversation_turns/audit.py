"""Reopen selected originals independently. Report duplicate quoted material across the two panels."""

import json
import zipfile
from collections import Counter, defaultdict

from demo.library_transfer.eval import study

from .sources import FRIENDS, LOCAL, OUT, QA, digest, normalized


def run():
    selection = study.read(OUT / "selection.json")
    with zipfile.ZipFile(QA) as z:
        archive = json.loads(z.read("QAConv-V1.1/article_full.json"))
        segments = json.loads(z.read("QAConv-V1.1/article_segment.json"))
        qa = {q["id"]: q for q in json.loads(z.read("QAConv-V1.1/tst.json"))}
    scenes = {s["title"]: s["paragraphs"][0] for s in study.read(FRIENDS)["data"]}
    signatures = {}
    seen_names = defaultdict(set)
    groups = defaultdict(set)
    totals = Counter()
    for panel in "AB":
        base = LOCAL / panel
        lookup = {q["id"]: q for q in study.read(base / "questions.json")}
        for row in selection["selected"]:
            if row["panel"] != panel:
                continue
            doc, qid = row["original"], row["id"]
            q = lookup[qid]
            saved = study.read(base / "sources" / (q["file"] + ".json"))
            if row["family"] == "fiction":
                s = scenes[doc]
                original = [(str(t["uid"]), ", ".join(t["speakers"]), t["utterance"]) for t in s["utterances:"]]
                assert q["question"] == next(x["question"] for x in s["qas"] if x["id"] == qid)
            else:
                src = qa[qid]
                assert not src["QG"] and src["article_full_id"] == [doc] and src["question"] == q["question"]
                full = archive[doc]
                lookup_turn = {t["id"]: t for t in full}
                for t in segments[src["article_segment_id"]]["seg_dialog"]:
                    assert t == lookup_turn[t["id"]]
                    totals["segmentTurnsExactlyInFullOriginal"] += 1
                original = [(str(t["id"]), t["speaker"], t["text"]) for t in full]
            assert len(original) == len(saved["turns"]) == row["size"]
            text = saved["text"]
            assert text == "\n".join(name + ": " + body for _, name, body in original)
            assert digest(text) == row["sha256"]
            seen_names[panel].add(doc)
            groups[panel].add(row["group"])
            bodies = Counter()
            for (uid, name, body), t in zip(original, saved["turns"], strict=True):
                assert uid == t["uid"] and name == t["name"]
                assert text[t["lo"] : t["body"]] == name + ": " and text[t["body"] : t["hi"]] == body
                material = normalized(body)
                if len(material) >= 60:
                    bodies[digest(material)] += 1
                totals["sourceTurns"] += 1
            signatures[panel, doc] = bodies
    assert seen_names["A"].isdisjoint(seen_names["B"]) and groups["A"].isdisjoint(groups["B"])
    members = {p: set().union(*(s.keys() for (g, _), s in signatures.items() if g == p)) for p in "AB"}
    dup = {}
    for p, other in (("A", "B"), ("B", "A")):
        dup[p] = []
        for (g, doc), counts in signatures.items():
            if p != g:
                continue
            shared = sum(n for fingerprint, n in counts.items() if fingerprint in members[other])
            dup[p].append(dict(doc=doc, shared=shared, substantialTurns=sum(counts.values())))
    facts = dict(
        selected=study.filehash(OUT / "selection.json"),
        sourceFiles={p: len(s) for p, s in seen_names.items()},
        groups={p: len(s) for p, s in groups.items()},
        counts=dict(totals),
        crossPanelTurnDuplication=dup,
        measure="Count exact normalized bodies at least 60 characters long, even if the speaker label differs.",
    )
    study.write_once(OUT / "source-audit.json", facts)
    print(facts["counts"], {p: sum(s["shared"] for s in rows) for p, rows in dup.items()})


if __name__ == "__main__":
    run()
