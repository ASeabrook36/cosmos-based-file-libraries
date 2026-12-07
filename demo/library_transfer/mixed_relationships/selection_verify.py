"""Independently bind all mixed-panel evidence to complete physical source surfaces without any retrieval outputs."""

from collections import Counter
from urllib.parse import unquote

from . import selection_common as c
from . import selection_keys as keys
from . import selection_links as links


def verify():
    frozen = c.read(c.OUT / "source-lock.json")
    current = c.read(c.OUT / "selection-lock.json")
    assert all(c.digest((c.OUT / f).read_bytes()) == h for f, h in frozen["core"].items())
    assert all(c.digest((c.OUT / "blobs" / f).read_bytes()) == h for f, h in frozen["blobs"].items())
    owners = {}
    questions = set()
    allids = set()
    bodies = set()
    linked_names = set()
    report = {}
    for p in "AB":
        dest = c.OUT / p
        library = c.read(dest / "library.json")
        q = {z["id"]: z["question"] for z in c.read(dest / "questions.json")}
        gold = c.read(dest / "eval/gold.json")
        sc = {z["id"]: z for z in c.read(dest / "scope.json")}
        assert (
            len(set(q.values())) == len(q) and set(q) == {z["id"] for z in gold} == sc.keys() and not q.keys() & allids
        )
        allids.update(q)
        for s in q.values():
            assert c.norm(s) not in questions
            questions.add(c.norm(s))
        tables = library["linkedTables"]
        originals = {}
        names = set()
        seen_wiki = set()
        counts = Counter()
        raw_table = {}
        for t in tables:
            tab = c.read(c.OUT / "blobs" / (t["tableBlob"] + ".json"))
            targets = c.read(c.OUT / "blobs" / (t["passageBlob"] + ".json"))
            lines = [keys.oneline(tab[k]) for k in ("title", "section_title", "intro", "section_text")]
            lines += [" | ".join(keys.oneline(z[0]) for z in tab["header"])]
            lines += [" | ".join(keys.oneline(v[0]) for v in row) for row in tab["data"]]
            did = "table-" + c.digest(t["table"])[:12]
            originals[did] = "\n".join(lines)
            raw_table[did] = originals[did]
            names.add(c.title(t["title"]))
            for target, body in targets.items():
                if not body.strip():
                    continue
                aid = "article-" + c.digest(target + "\0" + body)[:12]
                label = unquote(target.removeprefix("/wiki/")).replace("_", " ")
                text = label + "\n" + body
                assert originals.setdefault(aid, text) == text
                seen_wiki.add(c.title(target))
                names.add(c.title(target))
        assert not names & linked_names
        linked_names.update(names)
        for d in library["documents"]:
            text = (dest / d["path"]).read_text()
            assert c.digest(text) == d["sha256"] and d["sha256"] not in bodies
            bodies.add(d["sha256"])
            originals[d["document"]] = text
        question_docs = set()
        for z in gold:
            i = z["id"]
            assert (
                z["question"] == q[i]
                and z["sourceDocument"] in originals
                and z["sourceDocument"] == sc[i]["sourceDocument"]
            )
            assert z["sourceDocument"] not in question_docs
            question_docs.add(z["sourceDocument"])
            assert z["sourceDocument"] not in owners
            owners[z["sourceDocument"]] = p
            counts["cohort/" + z["cohort"]] += 1
            counts["namespace/" + z["genre"]] += 1
            if z["genre"] == "hybridqa":
                nodes = z["publishedEvidence"]["verifiedAnswerNodes"]
                counts["linkedQuestionWithVerifiedPassage"] += any(v["kind"] == "passage" for v in nodes)
                counts["linkedAnswerAlsoFoundInItsFullTable"] += bool(
                    keys.phrase(raw_table[z["sourceDocument"]], z["answer"])
                )
                ts = links.stems(z["sourceTable"])
                competitors = [len(ts & links.stems(v["table"])) for v in tables if v["table"] != z["sourceTable"]]
                counts["tableTargetWithOneSharedTitleWord"] += max(competitors) >= 1
                counts["tableTargetWithTwoSharedTitleWords"] += max(competitors) >= 2
            for f in z["facts"]:
                for path in [f["evidence"], *f.get("alternatives", [])]:
                    for a in path:
                        text = originals[a["document"]]
                        lo = a["start"]
                        hi = a["end"]
                        assert 0 <= lo < hi <= len(text) and text[lo:hi] == a["quote"]
                        assert (
                            text.count("\n", 0, lo) + 1 == a["start_line"]
                            and text.count("\n", 0, hi - 1) + 1 == a["end_line"]
                        )
                        counts["verifiedEvidenceSpansAcrossAlternativePaths"] += 1
        counts["ordinaryDocumentsIncludingDistractors"] = len(library["documents"])
        counts["linkedTableDocuments"] = len(tables)
        counts["distinctWikipediaLinkedDestinationNames"] = len(seen_wiki)
        counts["distinctDeliveredPhysicalSources"] = len(originals)
        counts["repeatedHistoricalHybridQADestinationNames"] = len(
            c.read(dest / "history-overlap.json")["graphHistory"]
        )
        counts["fullOriginalSourceWords"] = sum(len(v.split()) for v in originals.values())
        counts["exactPublisherSpanAvailable"] = sum(bool(z["facts"][0]["evidence"]) for z in gold)
        counts["freshFullNQRevisions"] = sum(
            z.get("distinctFromHistoricalNQ", False) for z in c.read(dest / "provenance.json")
        )
        report[p] = dict(counts)
        assert c.digest((dest / "eval/gold.json").read_bytes()) == current["panels"][p]["goldSHA256"]
    c.write(
        c.OUT / "coverage-audit.json",
        dict(
            sourceLock=c.digest((c.OUT / "source-lock.json").read_bytes()),
            selectionLock=c.digest((c.OUT / "selection-lock.json").read_bytes()),
            panels=report,
            uniqueQuestionIDs=len(allids),
            uniqueQuestionWording=len(questions),
            differentQuestionSources=len(owners),
            criterion="Original named page, source body, question and coordinates replayed without access to reader "
            "or grading outcomes. Weak publisher traces can admit more than one endpoint or a table-only answer.",
        ),
    )
    print(report, flush=True)


if __name__ == "__main__":
    verify()
