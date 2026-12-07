"""Prospectively select previously untouched government agencies and human questions without reader or score access."""

from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import doc2dial_sections as original
from demo.library_transfer.eval import doc2dial_short as short
from demo.library_transfer.eval import doc2dial_transfer as fixture
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships import selection_common as seals

OUT = study.root_for("doc2dial-agency-replication")
DOMAINS = ("dmv", "studentaid")
SALT = "native-nearby-independent-agencies-20261206/v1/"


def order(kind, v):
    return study.qc.digest((SALT + kind + "/" + str(v)).encode())


def select():
    old = OUT / "selection-lock.json"
    if old.exists():
        for s, h in study.read(old)["files"].items():
            assert study.filehash(OUT / s) == h
        return
    inventory = study.read(fixture.CACHE / "doc2dial-v.json")
    verify = {v["name"]: v["sha"] for v in inventory}
    paths = {
        "doc2dial_doc.json": fixture.CACHE / "d2-doc.json",
        "doc2dial_dial_train.json": fixture.CACHE / "d2-train.json",
    }
    for n, p in paths.items():
        assert seals.blob(p.read_bytes()) == verify[n]
    raw = study.read(paths["doc2dial_doc.json"])["doc_data"]
    dialogs = study.read(paths["doc2dial_dial_train.json"])["dial_data"]
    documents = {k: raw[k] for k in DOMAINS}
    with patch.object(fixture, "OUT", OUT):
        historical, titles, anchors, oldqs, nprior = fixture.audit_prior(documents)
    for panel in "AB":
        for v in study.read(fixture.OUT / panel / "files.json").values():
            titles.add(v["rootTitle"])
        for v in study.read(seals.OUT / "prose-selection.json")["groups"][panel]:
            if v["namespace"] == "government":
                titles.add(fixture.root_title(v["upstream"]))
                oldqs.update([q["question"] for q in [v.get("q", {})] if "question" in q])
    groups = defaultdict(lambda: defaultdict(list))
    eligible = defaultdict(lambda: defaultdict(list))
    reasons = Counter()
    for domain in DOMAINS:
        for key, doc in sorted(documents[domain].items()):
            cluster = fixture.root_title(doc["title"])
            if (domain, key) in historical or cluster in titles or len(anchors.get((domain, key), set())) >= 2:
                reasons[domain + "/previouslyUsed"] += 1
                continue
            txt, sp, heads = fixture.project(doc)
            qs = fixture.question_candidates(dialogs[domain].get(key, []), sp, oldqs)
            obj = dict(
                upstream=key,
                domain=domain,
                root=cluster,
                span=sp,
                original=doc["doc_text"],
                text=txt,
                cases=qs,
                headings=heads,
            )
            groups[domain][cluster].append(obj)
            if qs:
                eligible[domain][cluster].append(obj)
            reasons[domain + ("/questionFile" if qs else "/distractorOnly")] += 1
    panels = {p: [] for p in "AB"}
    taken = set()
    questions = set()
    for domain in DOMAINS:
        ordered = sorted(set(eligible[domain]) - taken, key=lambda k: order("target/" + domain, k))
        n = min(8, len(ordered) // 2)
        assert n > 0, domain
        for ix, p in enumerate("AB"):
            for cluster in ordered[ix * n : (ix + 1) * n]:
                doc = min(eligible[domain][cluster], key=lambda v: order("revision", v["upstream"]))
                q = min(doc["cases"], key=lambda v: order("question", v["id"]))
                qnorm = tuple(fixture.words(q["question"]))
                assert qnorm not in questions and cluster not in taken
                questions.add(qnorm)
                taken.add(cluster)
                panels[p].append((doc, q))
        print(domain, "distinct fresh question topics", len(ordered), "questions/panel", n, flush=True)
    for domain in DOMAINS:
        ordered = sorted(set(groups[domain]) - taken, key=lambda k: order("distractor/" + domain, k))
        n = min(16, len(ordered) // 2)
        for ix, p in enumerate("AB"):
            for cluster in ordered[ix * n : (ix + 1) * n]:
                d = min(groups[domain][cluster], key=lambda v: order("revision", v["upstream"]))
                assert cluster not in taken
                taken.add(cluster)
                panels[p].append((d, None))
    locks = {}
    for p, docs in panels.items():
        dest = OUT / p
        corpus = dest / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        files = {}
        gold = []
        proof = []
        for d, q in docs:
            name = d["domain"] + "-" + order("filename", d["upstream"])[:12] + ".md"
            f = corpus / name
            if f.exists():
                assert f.read_text() == d["text"]
            else:
                f.write_text(d["text"])
            files[name] = dict(
                upstreamId=d["upstream"],
                rootTitle=d["root"],
                bodySHA256=study.qc.digest(d["original"].encode()),
                sha256=study.filehash(f),
                role="question" if q else "distractor",
                authoredHeadings=d["headings"],
            )
            if not q:
                continue
            qid = "R" + order("qid", q["id"])[:16]
            solution = [v for i in q["solution"] for v in d["span"][i]]
            condition = [v for i in q["condition"] for v in d["span"][i]]
            ev = [
                dict(
                    document=name,
                    start_line=d["text"].count("\n", 0, a) + 1,
                    end_line=d["text"].count("\n", 0, b - 1) + 1,
                    quote=d["text"][a:b],
                )
                for a, b, _, _ in solution
            ]
            gold.append(
                dict(
                    id=qid,
                    genre=d["domain"],
                    kind="published first government service question",
                    question=q["question"],
                    answer=q["answer"],
                    sourceDocument=name,
                    upstreamQuestion=q["id"],
                    facts=[dict(text=q["answer"], evidence=ev)],
                )
            )
            proof.append(
                dict(
                    id=qid,
                    document=name,
                    agentSpanIDs=q["solution"],
                    userSpanIDs=q["condition"],
                    solution=solution,
                    condition=condition,
                )
            )
        for n, z in [("files", files), ("gold", gold), ("proof", proof)]:
            study.write_once(dest / (n + ".json"), z)
        for f in [*corpus.glob("*.md"), dest / "files.json", dest / "gold.json", dest / "proof.json"]:
            locks[str(f.relative_to(OUT))] = study.filehash(f)
    audit = dict(
        official={n: dict(sha256=study.filehash(f), gitBlob=verify[n]) for n, f in paths.items()},
        historicalSourceSnapshots=nprior,
        historicalKeys=len(oldqs),
        exclusionCounts=dict(reasons),
        countQuestions=len(questions),
        selectedSourceFamilies=len(taken),
        programSHA256=study.filehash(Path(__file__)),
        rule="Sealed agency transfer without a heading count or length filter.",
    )
    study.write_once(OUT / "selection-audit.json", audit)
    for f in (OUT / "selection-audit.json", OUT / "protocol.md"):
        locks[f.name] = study.filehash(f)
    study.write_once(old, dict(files=locks))
    print("agency source seal", study.filehash(old), flush=True)


def openings():
    select()
    assert (OUT / "literal-reference-audit.json").is_file()
    # Freeze exact previous source-only ranking, windowing, crop and placebo implementations for these cases.
    study.write_once(
        OUT / "source-protocol.json",
        dict(
            selectionSHA256=study.filehash(OUT / "selection-lock.json"),
            plan=study.filehash(OUT / "protocol.md"),
            reader=study.filehash(Path(original.__file__)),
            shortReader=study.filehash(Path(short.__file__)),
            commonPacker=study.filehash(Path(original.reader.__file__)),
            route="One predeclared 300-token whole-library native comparison and descriptive matched scoped source checks.",
        ),
    )
    study.write_once(
        OUT / "short-control-protocol.json",
        dict(source=study.filehash(OUT / "source-protocol.json"), arms=["fixed125", "near125", "fixed190", "near190"]),
    )
    with patch.object(original, "OUT", OUT), patch.object(original, "freeze_protocol", lambda: None):
        for p in "AB":
            original.build(p)
        short.run()
        # score('B') checks that a route was fixed in advance. Seal it before either panel is scored.
        study.write_once(
            OUT / "nomination.json",
            dict(selected={"scope": "library", "cap": 300}, plan=study.filehash(OUT / "protocol.md")),
        )
        for p in "AB":
            original.score(p)


if __name__ == "__main__":
    import argparse

    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("action", choices=["select", "openings"])
    if a.parse_args().action == "select":
        select()
    else:
        openings()
