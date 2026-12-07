"""Independently select and source-bind never-used official government guidance files and first dialogue questions."""

import bisect
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.public_panel.prepare import FILES, norm, order

OUT = study.root_for("doc2dial-direct-sections")
CACHE = Path("/private/tmp/library-public-bench")
SALT = "doc2dial-ordered-source-transfer/20261206/v1"
DOMAINS = ("dmv", "ssa", "studentaid", "va")
PANELS = ("A", "B")
WORD = re.compile(r"[^\W_]+", re.UNICODE)
QUESTION = re.compile(
    r"^(?:what|when|where|how|why|which|who|can|could|will|would|is|are|does|do|am|did|should|may|must|if)\b", re.I
)


def words(s):
    return WORD.findall(s.casefold())


def root_title(s):
    return " ".join(words(re.sub(r"#\d+(?:_\d+)?$", "", s).strip()))


def tracked_paths(glob):
    proc = subprocess.run(
        ["rg", "--files", "--hidden", "-g", glob, "records", "demo"],
        cwd=study.ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode not in (0, 1):
        proc.check_returncode()
    return [study.ROOT / f for f in proc.stdout.splitlines() if not (study.ROOT / f).is_relative_to(OUT)]


def audit_prior(docs):
    excluded_ids = set()
    oldtitles = set()
    seen_files = set()
    old_questions = set()
    anchor_index = defaultdict(list)
    hit_by_source = defaultdict(set)
    for genre, ds in docs.items():
        for key, d in ds.items():
            w = words(d["doc_text"])
            for pct in (0.15, 0.4, 0.7):
                i = int(pct * (len(w) - 20))
                if i >= 0:
                    a = tuple(w[i : i + 20])
                    anchor_index[a[0]].append(((genre, key), a))
    for f in tracked_paths("**/provenance.json"):
        z = study.read(f)
        files = z.get("files", {}) if isinstance(z, dict) else {}
        if not isinstance(files, dict):
            continue
        for v in files.values():
            if isinstance(v, dict) and v.get("genre") in DOMAINS and v.get("upstreamId"):
                excluded_ids.add((v["genre"], str(v["upstreamId"])))
                if v.get("title"):
                    oldtitles.add(root_title(v["title"]))
    text_files = tracked_paths("**/corpus/*.md") + tracked_paths("**/corpus/*.txt")
    for f in text_files:
        sha = study.filehash(f)
        if sha in seen_files:
            continue
        seen_files.add(sha)
        s = f.read_text(errors="replace")
        first = next((ln.removeprefix("# ") for ln in s.splitlines() if ln.startswith("# ")), "")
        if first:
            oldtitles.add(root_title(first))
        w = words(s)
        for i, k in enumerate(w):
            if k in anchor_index:
                present = tuple(w[i : i + 20])
                for owner, anchor in anchor_index[k]:
                    if present == anchor:
                        hit_by_source[owner].add(anchor)
    for f in tracked_paths("**/gold.json"):
        content = study.read(f)
        if isinstance(content, list):
            for q in content:
                if isinstance(q, dict):
                    if "upstreamQuestion" in q:
                        old_questions.add(str(q["upstreamQuestion"]))
                    if isinstance(q.get("question"), str):
                        old_questions.add(" ".join(words(q["question"])))
    return excluded_ids, oldtitles, hit_by_source, old_questions, len(seen_files)


def raw_heading(s):
    return re.fullmatch(r"h([1-6])", s["tag"])


def project(d):
    raw = d["doc_text"]
    inserts = {}
    for v in d["spans"].values():
        a, b = v["start_sp"], v["end_sp"]
        assert raw[a:b] == v["text_sp"]
        h = raw_heading(v)
        if not h:
            continue
        first = a + len(raw[a:b]) - len(raw[a:b].lstrip())
        at = raw.rfind("\n", 0, first) + 1
        assert not raw[at:first].strip() and "\n" not in raw[a:b].strip()
        mark = "#" * int(h[1]) + " "
        assert inserts.setdefault(at, mark) == mark
    positions = sorted(inserts)
    counts = [0]
    for p in positions:
        counts.append(counts[-1] + len(inserts[p]))
    parts = []
    cursor = 0
    for p in positions:
        parts.extend((raw[cursor:p], inserts[p]))
        cursor = p
    parts.append(raw[cursor:])
    text = "".join(parts)

    def literal(v):
        a, b = v["start_sp"], v["end_sp"]
        frag = raw[a:b]
        if not frag.strip():
            return []
        a += len(frag) - len(frag.lstrip())
        b -= len(frag) - len(frag.rstrip())
        bounds = [a, *[p for p in positions if a < p < b], b]
        out = []
        for left, right in zip(bounds, bounds[1:], strict=False):
            u = left + counts[bisect.bisect_right(positions, left)]
            v = right + counts[bisect.bisect_left(positions, right)]
            assert text[u:v] == raw[left:right]
            if text[u:v].strip():
                out.append([u, v, left, right])
        return out

    return text, {str(k): literal(v) for k, v in d["spans"].items()}, len(positions)


def question_candidates(dialogues, spans, old):
    result = []
    for dia in dialogues:
        if len(dia["turns"]) < 2:
            continue
        user, agent = dia["turns"][:2]
        q = norm(user["utterance"])
        if user["role"] != "user" or agent["role"] != "agent" or agent["da"] != "respond_solution":
            continue
        if len(words(q)) < 6 or not ("?" in q or QUESTION.match(q)):
            continue
        if str(dia["dial_id"]) in old or " ".join(words(q)) in old:
            continue
        needed = [str(a["sp_id"]) for a in agent["references"]]
        condition = [str(a["sp_id"]) for a in user["references"]]
        if not needed or not all(spans.get(i) for i in needed + condition):
            continue
        result.append(
            dict(
                id=dia["dial_id"],
                question=q,
                answer=norm(agent["utterance"]),
                solution=list(dict.fromkeys(needed)),
                condition=list(dict.fromkeys(condition)),
            )
        )
    return result


def prepare():
    if (OUT / "selection-lock.json").exists():
        z = study.read(OUT / "selection-lock.json")
        for f, h in z["files"].items():
            assert study.filehash(OUT / f) == h
        return
    source = CACHE / "d2-doc.json"
    dialogue = CACHE / "d2-validation.json"
    docs = study.read(source)["doc_data"]
    dialogs = study.read(dialogue)["dial_data"]
    original = [dict(name=f.name, url=FILES[f.name], sha256=study.filehash(f)) for f in (source, dialogue)]
    ids, titles, prior_text, old_q, nprior = audit_prior(docs)
    summary = Counter()
    cases = defaultdict(dict)
    support = defaultdict(dict)
    for genre in DOMAINS:
        for key, d in sorted(docs[genre].items()):
            family = root_title(d["title"])
            if (genre, key) in ids or family in titles or len(prior_text.get((genre, key), set())) >= 2:
                reason = "previousSource"
            elif len(words(d["doc_text"])) < 150 or sum(bool(raw_heading(s)) for s in d["spans"].values()) < 2:
                reason = "tooShortOrNoHeadings"
            else:
                text, spans, heads = project(d)
                c = question_candidates(dialogs[genre].get(key, []), spans, old_q)
                row = dict(
                    domain=genre,
                    upstream=key,
                    family=family,
                    text=text,
                    original=d["doc_text"],
                    spans=spans,
                    headings=heads,
                    candidates=c,
                )
                support[genre].setdefault(family, []).append(row)
                if c:
                    cases[genre].setdefault(family, []).append(row)
                reason = "eligibleWithQuestion" if c else "eligibleDistractor"
            summary[genre, reason] += 1
    panels = {p: [] for p in PANELS}
    selected_titles = set()
    selected_q = set()
    selected_text = set()
    for domain in DOMAINS:
        names = sorted(set(cases[domain]) - selected_titles, key=lambda k: order(SALT + "/family/" + domain, k))
        k = min(8, len(names) // 2)
        for ix, panel in enumerate(PANELS):
            for name in names[ix * k : (ix + 1) * k]:
                chosen = min(cases[domain][name], key=lambda d: order(SALT + "/file", d["upstream"]))
                candidates = [q for q in chosen["candidates"] if " ".join(words(q["question"])) not in selected_text]
                q = min(candidates, key=lambda z: order(SALT + "/question", str(z["id"])))
                assert name not in selected_titles and q["id"] not in selected_q
                selected_titles.add(name)
                selected_q.add(q["id"])
                selected_text.add(" ".join(words(q["question"])))
                panels[panel].append((chosen, q))
        print(domain, "fresh candidate roots", len(names), "questions/panel", k, flush=True)
    for domain in DOMAINS:
        names = sorted(set(support[domain]) - selected_titles, key=lambda k: order(SALT + "/distractor/" + domain, k))
        k = min(8, len(names) // 2)
        for ix, panel in enumerate(PANELS):
            for name in names[ix * k : (ix + 1) * k]:
                assert name not in selected_titles
                selected_titles.add(name)
                panels[panel].append(
                    (min(support[domain][name], key=lambda d: order(SALT + "/distractor-file", d["upstream"])), None)
                )
    locks = {}
    for label, rows in panels.items():
        dest = OUT / label
        corpus = dest / "corpus"
        corpus.mkdir(exist_ok=True, parents=True)
        gold = []
        metadata = {}
        positions = []
        for d, q in rows:
            key = d["upstream"]
            genre = d["domain"]
            name = genre + "-" + order("direct-section-transfer", key)[:12] + ".md"
            path = corpus / name
            if not path.exists():
                path.write_bytes(d["text"].encode())
            assert path.read_bytes() == d["text"].encode()
            metadata[name] = dict(
                upstreamId=key,
                rootTitle=d["family"],
                bodySHA256=study.qc.digest(d["original"].encode()),
                sha256=study.filehash(path),
                role="question" if q else "distractor",
                authoredHeadings=d["headings"],
            )
            if not q:
                continue
            qid = "D" + order("direct-dialogue", str(q["id"]))[:16]

            def ranges(keys, d=d):
                return [z for i in keys for z in d["spans"][i]]

            exact = ranges(q["solution"])
            extra = ranges(q["condition"])
            ev = []
            for a, b, _, _ in exact:
                lo = d["text"].count("\n", 0, a) + 1
                hi = d["text"].count("\n", 0, b - 1) + 1
                ev.append(dict(document=name, start_line=lo, end_line=hi, quote=d["text"][a:b]))
            gold.append(
                dict(
                    id=qid,
                    genre=genre,
                    kind="published first government service question",
                    question=q["question"],
                    answer=q["answer"],
                    sourceDocument=name,
                    upstreamQuestion=q["id"],
                    facts=[dict(text=q["answer"], evidence=ev)],
                )
            )
            positions.append(
                dict(
                    id=qid,
                    document=name,
                    agentSpanIDs=q["solution"],
                    userSpanIDs=q["condition"],
                    solution=exact,
                    condition=extra,
                )
            )
        assert len(gold) >= 12
        for k, obj in [("gold", gold), ("proof", positions), ("files", metadata)]:
            study.write_once(dest / (k + ".json"), obj)
        for f in dest.rglob("*"):
            if f.is_file():
                locks[str(f.relative_to(OUT))] = study.filehash(f)
    prior = dict(
        previousDistinctSourceSnapshots=nprior,
        previousSourceTitles=len(titles),
        previousDialogueOrQuestionKeys=len(old_q),
        officialSources=original,
        counts={f"{g}/{k}": v for (g, k), v in summary.items()},
        rule="Exclude exact prior upstream, normalized original root title or two distinct matching 20-word original "
        "body extracts. Check archived corpora, provenance and gold. Split by article family without replacement. "
        "One original immediate first question and publisher-annotated solution reply per selected article. One "
        "predeclared seeded order, no question rewrites. Known-file and library scopes retain exactly this wording.",
    )
    study.write_once(OUT / "selection-audit.json", prior)
    locks["selection-audit.json"] = study.filehash(OUT / "selection-audit.json")
    study.write_once(OUT / "selection-lock.json", dict(files=locks))
    print("Frozen", len(selected_q), "questions,", [len(v) for v in panels.values()], "files.", flush=True)


if __name__ == "__main__":
    prepare()
