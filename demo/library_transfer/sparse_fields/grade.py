"""Grade immutable source packets after installation and search. Learned labels cannot support a citation."""

import argparse
import re
from functools import cache

from demo.library_transfer.eval import study, techqa_sections
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.minimal_evidence.exposure import packet_ranges

from .field import OUT, PANELS


def bounds(text):
    pos = [0]
    for line in text.splitlines(keepends=True):
        pos.append(pos[-1] + len(line))
    return pos


def public_targets(root, texts, starts):
    references = study.read(root / "original-reference.json")
    result = {}
    notes = {}
    for q in references:
        doc = q["document"]
        src = texts[doc]
        targets = []
        flags = []
        for ref in q["originalEvidence"]:
            s = ref["text"]
            family = q["family"]
            if not s.strip():
                continue
            if family == "contract":
                a, b = ref["start"], ref["end"]
                assert src[a:b] == s
                starts_at = [(a, b)]
            elif family == "privacy":
                a = starts[doc][ref["line"] - 1]
                b = a + len(s)
                assert src[a:b] == s
                starts_at = [(a, b)]
            else:
                # Join only whitespace. Locate exact cited visible source characters; retain all identical occurrences.
                pattern = r"\s*".join(map(re.escape, re.findall(r"\S+", s)))
                if s.strip()[0].isalnum():
                    pattern = r"(?<!\w)" + pattern
                if s.strip()[-1].isalnum():
                    pattern += r"(?!\w)"
                starts_at = [m.span() for m in re.finditer(pattern, src)]
            flags.append(len(starts_at))
            groups = []
            for a, b in starts_at:
                assert "".join(src[a:b].split()) == "".join(s.split())
                groups.append([(a + m.start(), a + m.end(), 0, 0) for m in re.finditer(r"\S+", src[a:b])])
            targets.append(groups)
        result[q["id"]] = targets
        notes[q["id"]] = dict(
            id=q["id"],
            source=q["upstream"],
            family=q["family"],
            publishedSpans=len(targets),
            mappedSpans=sum(bool(x) for x in flags),
            ambiguousMatches=sum(x > 1 for x in flags),
        )
    return result, notes


def run(panel, words=False, sections=False):
    assert not (words and sections)
    root = study.RECORDS / PANELS[panel]
    base = OUT / panel
    out = base / ("word-ablation" if words else "section-profiles") if words or sections else base
    assert all(study.filehash(out / k) == h for k, h in study.read(out / "rank-lock.json").items())
    sources = study.read(base / "source-lock.json")["documents"]
    texts = {doc: (root / "corpus" / doc).read_text() for doc in sources}
    assert all(study.filehash(root / "corpus" / doc) == h for doc, h in sources.items())
    docmap = {doc: (text.splitlines(), sources[doc]) for doc, text in texts.items()}
    starts = {d: bounds(s) for d, s in texts.items()}
    packets = load(base / "packets.json.gz")
    if words or sections:
        packets.update(load(out / "additional-packets.json.gz"))
    qs = study.read(out / "questions-and-views.json")
    source_rows = {}

    @cache
    def visible(h):
        return packet_ranges(packets[h], docmap)

    for h in packets:
        visible(h)
    if panel.startswith("U"):
        gold = ProofCoverage(panel)
        prev = study.read(study.root_for("sparse-" + panel.lower()) / "views.json")
        byid = {x["id"]: x for x in prev}
        legacy = {
            p + near: q + near
            for p, q in (
                ("sparse", "sparse"),
                ("plainFusion", "sparseFusion"),
                ("concat", "contextSparse"),
                ("concatFusion", "contextSparseFusion"),
            )
            for near in ("", "Near")
        }
        for q in qs:
            for new, old in legacy.items():
                if (words and new.startswith("concat")) or (sections and not new.startswith("plainFusion")):
                    continue
                a = packets[q["arms"]["library"][new]]
                b = byid[q["id"]]["arms"][old]
                assert a == b, (panel, q["id"], new)
    elif panel.startswith("Tech"):
        gold = {q["id"]: q for q in study.read(root / "proof.json")}
    else:
        gold, source_rows = public_targets(root, texts, starts)
    res = []
    for q in qs:
        doc = q["file"]
        qid = q["id"]
        memo = {}
        for scope, arms in q["arms"].items():
            for arm, h in arms.items():
                if scope == "activeFile":
                    assert all(s["document"] == doc for s in packets[h]["sources"])
                if h not in memo:
                    if panel.startswith("U"):
                        complete = gold.score(qid, packets[h])
                        any_ = None
                    else:
                        shown = [
                            (starts[doc][line - 1] + a, starts[doc][line - 1] + b)
                            for (d, line), parts in visible(h).items()
                            if d == doc
                            for a, b in parts
                        ]
                        if panel.startswith("Tech"):
                            key = gold[qid]
                            assert key["document"] == doc
                            complete, portion = techqa_sections.assess(key["witness"], shown)
                            any_ = portion > 0
                        else:
                            statuses = [
                                any(techqa_sections.assess(w, shown)[0] for w in alts) if alts else None
                                for alts in gold[qid]
                            ]
                            complete = all(statuses) if statuses and None not in statuses else None
                            any_ = any(statuses) if any(s is not None for s in statuses) else None
                    memo[h] = (complete, any_)
                complete, any_ = memo[h]
                res.append(
                    dict(
                        id=qid,
                        doc=doc,
                        family=q["family"],
                        scope=scope,
                        arm=arm,
                        complete=complete,
                        any=any_,
                        view=h,
                        tokens=packets[h]["tokens"],
                    )
                )
    study.write_once(
        out / "graded.json",
        dict(
            rank=study.filehash(out / "rank-lock.json"),
            sourceVerification="every returned receipt checked against original text and SHA256",
            keys=source_rows,
            outcomes=res,
        ),
    )
    print(panel, len(res), "graded source comparisons", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    cli.add_argument("--words", action="store_true")
    cli.add_argument("--sections", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.words, args.sections)
