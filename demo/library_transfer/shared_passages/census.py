"""Find repeated source words in ordinary openings, retaining both physical locations."""

import gzip
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from demo.library_transfer.claim_evidence import heading_only
from demo.library_transfer.conversation_turns import sources as dialogue
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships import search as mixed
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.versioned_library import prepare as versions

OUT = study.root_for("shared-passages")
HERE = Path(__file__).resolve().parent
MIN_WORDS = 24
MIN_CHARS = 100
WORD = re.compile(r"\S+")
PROSE = re.compile(r"\w+")
R = study.RECORDS


@dataclass(frozen=True)
class Piece:
    doc: str
    lo: int
    text: str


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def postings(parts, *, normalized):
    lex = PROSE if normalized else WORD
    found = defaultdict(list)
    runs = []
    overlaps = Counter()
    for k, part in enumerate(parts):
        words = list(lex.finditer(part.text))
        keys = [w.group().casefold() if normalized else w.group() for w in words]
        prior = []
        cursor = 0
        for i in range(len(keys) - MIN_WORDS + 1):
            seed = tuple(keys[i : i + MIN_WORDS])
            if i >= cursor:
                winners = []
                for old_index, old_i, old_words, old_keys in found.get(seed, ()):
                    old = parts[old_index]
                    n = MIN_WORDS
                    a, c = words[i].start(), old_words[old_i].start()
                    if old.doc == part.doc and old.lo + c == part.lo + a:
                        continue
                    while i + n < len(words) and old_i + n < len(old_words) and keys[i + n] == old_keys[old_i + n]:
                        n += 1
                    if not normalized:
                        # A mismatch in the middle still permits a literal prefix of at least MIN_WORDS.
                        for j in range(1, n):
                            if (
                                part.text[words[i + j - 1].end() : words[i + j].start()]
                                != old.text[old_words[old_i + j - 1].end() : old_words[old_i + j].start()]
                            ):
                                n = j
                                break
                    if n < MIN_WORDS:
                        continue
                    b, d = words[i + n - 1].end(), old_words[old_i + n - 1].end()
                    if (
                        b - a < MIN_CHARS
                        or old.doc == part.doc
                        and max(part.lo + a, old.lo + c) < min(part.lo + b, old.lo + d)
                    ):
                        continue
                    if not normalized:
                        assert part.text[a:b] == old.text[c:d]
                    winners.append((n, old.doc != part.doc, -old_index, -old_i, a, b, c, d))
                if winners:
                    n, different, neg_idx, _, a, b, c, d = max(winners)
                    old = parts[-neg_idx]
                    runs.append(
                        dict(
                            later=[part.doc, part.lo + a, part.lo + b],
                            earlier=[old.doc, old.lo + c, old.lo + d],
                            tokens=tokens(part.text[a:b]),
                            otherFile=different,
                            words=n,
                        )
                    )
                    cursor = i + n
            prior.append((seed, (k, i, words, keys)))
        for seed, value in prior:
            found[seed].append(value)
        current = (part.lo, part.lo + len(part.text))
        for previous in parts[:k]:
            if previous.doc == part.doc:
                overlaps["chars"] += max(
                    0, min(current[1], previous.lo + len(previous.text)) - max(current[0], previous.lo)
                )
    return runs, overlaps["chars"]


def from_spans(texts, spans):
    parts = []
    for d, a, b, *_ in spans:
        s = texts[d]
        assert 0 <= a < b <= len(s)
        parts.append(Piece(str(d), a, s[a:b]))
    return parts


def openings():
    sampling = {r["id"]: r for r in study.read(dialogue.OUT / "selection.json")["selected"]}
    for panel in "AB":
        base = dialogue.LOCAL / panel
        docs = {f.stem: study.read(f)["text"] for f in (base / "sources").glob("*.json")}
        for r in load(dialogue.OUT / panel / "library.json.gz")["rows"]:
            if r["cap"] != 900:
                continue
            for arm, method in (("flat", "flat190"), ("near", "near425")):
                v = r["packets"][method]
                spans = [(r["docs"][d], a, b) for block in v["blocks"] for d, a, b in block]
                yield (
                    "conversation",
                    panel,
                    sampling[r["id"]]["cohort"],
                    r["id"],
                    arm,
                    900,
                    v["tokens"],
                    from_spans(docs, spans),
                )
        base = R / "row-repair-confirm" / panel
        ix = heading_only.corpus(base)
        texts = [p["text"] for p in ix.pages]
        cases = {r["id"]: r["cohort"] for r in study.read(base / "eval/claims.json")}
        manifest = study.read(base / "repair-search/complete.json")["questions"]
        for qid, sha in manifest.items():
            f = base / "repair-search" / (qid + ".json.gz")
            assert sha == study.filehash(f)
            row = load(f)["cases"]["900"]["views"]
            for arm, method in (("flat", "flat190"), ("near", "near425")):
                v = row[method]
                yield (
                    "encyclopedia",
                    panel,
                    cases[qid],
                    qid,
                    arm,
                    900,
                    v["sourceTokens"],
                    from_spans(texts, [span for block in v["blocks"] for span in block]),
                )
        library = mixed.library(R / "mixed-relationships" / panel)
        texts = {k: s.text for k, s in library.sources.items()}
        for r in study.read(R / ("mixed-relationships-library-" + panel.lower()) / "packets.json"):
            for arm, method in (("flat", "flat"), ("near", "nearby")):
                v = r[method]
                parts = from_spans(texts, v["ranges"])
                assert all(part.text in v["text"] for part in parts)
                yield ("mixed documents", panel, "all", r["id"], arm, 900, v["tokens"], parts)
        base = R / "paper-paragraph-confirmation" / panel
        for q in study.read(base / "neutral.json"):
            filename = q["document"]
            src = (base / "corpus" / filename).read_bytes()
            assert study.qc.digest(src) == q["sha256"]
            rows = load(base / "openings" / (q["id"] + ".json.gz"))["rows"]
            assert len(rows) == 1 and q["id"] == rows[0]["id"]
            for arm, method in (("flat", "flat425/900"), ("near", "near425/900")):
                v = rows[0]["views"][method]
                yield (
                    "scientific papers",
                    panel,
                    "all",
                    q["id"],
                    arm,
                    900,
                    v["tokens"],
                    from_spans({filename: src.decode()}, [(filename, a, b) for a, b in v["ranges"]]),
                )
    for stage, library in (("original", "doc2dial-direct-sections"), ("new", "doc2dial-agency-replication")):
        docs = {}
        for f in (R / library).glob("*/corpus/*.md"):
            assert f.name not in docs
            docs[f.name] = f.read_bytes().decode()
        for r in study.read(R / ("native-doc2dial-neighbors-" + stage) / "packets.json"):
            for arm, method in (("flat", "fixed125"), ("near", "near190")):
                v = r[method]
                parts = from_spans(docs, v["ranges"])
                assert all(p.text in v["text"] for p in parts)
                yield ("government guidance", stage, "all", r["id"], arm, 300, v["tokens"], parts)
    for domain in ("Software", "Legal"):
        base = versions.OUT / domain
        texts = [(versions.raw(domain) / d["path"]).read_bytes().decode() for d in study.read(base / "documents.json")]
        for q in load(base / "packets.json.gz"):
            for arm in ("flat", "near"):
                v = q["views"][arm]
                parts = from_spans(texts, v["ranges"])
                assert all(p.text in v["text"] for p in parts)
                yield ("versioned " + domain.lower(), domain, "all", q["id"], arm, 1900, v["tokens"], parts)


def run():
    study.write_once(
        OUT / "lock.json",
        dict(
            code=study.filehash(Path(__file__)),
            protocol=study.filehash(HERE / "protocol.md"),
            minWords=MIN_WORDS,
            minChars=MIN_CHARS,
        ),
    )
    rows = []
    for corpus, p, cohort, qid, arm, cap, used, parts in openings():
        exact, overlapping = postings(parts, normalized=False)
        near, _ = postings(parts, normalized=True)
        rows.append(
            dict(
                collection=corpus,
                panel=p,
                cohort=cohort,
                id=qid,
                arm=arm,
                cap=cap,
                used=used,
                rawRanges=len(parts),
                coordinateOverlapChars=overlapping,
                runs=exact,
                normalizedGross=sum(r["tokens"] for r in near),
            )
        )
    groups = defaultdict(list)
    for r in rows:
        groups[r["collection"], r["cohort"], r["arm"]].append(r)
    summary = {}
    for k, values in groups.items():
        gross = [sum(x["tokens"] for x in v["runs"]) for v in values]
        summary["/".join(k)] = dict(
            n=len(values),
            withRepeat=sum(bool(g) for g in gross),
            withRepeatOtherFile=sum(any(x["otherFile"] for x in v["runs"]) for v in values),
            fivePercent=sum(g >= 0.05 * v["used"] for g, v in zip(gross, values, strict=True)),
            eightTokenPointersFivePercent=sum(
                g - 8 * len(v["runs"]) >= 0.05 * v["used"] for g, v in zip(gross, values, strict=True)
            ),
            normalizedFivePercent=sum(v["normalizedGross"] >= 0.05 * v["used"] for v in values),
            meanGross=mean(gross),
            maxGross=max(gross),
            meanShown=mean(v["used"] for v in values),
            coordinateOverlapChars=sum(v["coordinateOverlapChars"] for v in values),
        )
    dest = OUT / "rows.json.gz"
    raw = gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0)
    if dest.exists():
        assert dest.read_bytes() == raw
    else:
        dest.write_bytes(raw)
    eligible = [
        g for k, g in summary.items() if ("/natural/flat" in k or "/all/flat" in k) and not k.startswith("versioned ")
    ]
    broad = sum(s["fivePercent"] >= 0.2 * s["n"] for s in eligible) >= 3
    vkeys = [s for k, s in summary.items() if k.startswith("versioned ") and k.endswith("/all/flat")]
    assert len(eligible) == 5 and len(vkeys) == 2
    version = all(s["fivePercent"] >= 0.2 * s["n"] for s in vkeys)
    study.write_once(
        OUT / "results.json",
        dict(
            rows=study.filehash(dest),
            lock=study.filehash(OUT / "lock.json"),
            broadGate=broad,
            versionGate=version,
            groups=summary,
        ),
    )
    print("Broad:", broad, "versioned:", version)
    for k, s in sorted(summary.items()):
        if k.endswith("/flat"):
            print(k, s["fivePercent"], s["n"], round(s["meanGross"], 1), flush=True)


if __name__ == "__main__":
    run()
