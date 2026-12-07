"""Select complete connector-backed legal and software edition series for independent mixed libraries."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import inventory_scope, prepare, routing

OUT = study.RECORDS / "mixed-operations"
SEED = "mixed-library-version-operations-v1"
FAMILIES = {
    "A": [
        ("history", "Change Retrieval (i)"),
        ("edition", "Version-Specific Content Retrieval"),
        ("compare", "Change Retrieval (e)"),
        ("ordinary", "Content Retrieval"),
    ],
    "B": [
        ("inventory", "Version Listing & Inquiry"),
        ("edition", "Version-Specific Content Retrieval"),
        ("compare", "Change Retrieval (e)"),
        ("ordinary", "Content Retrieval"),
    ],
}
ALIASES = {
    "nodejs": ("node js", "nodejs"),
    "golang": ("golang", "go"),
    "pytorch": ("pytorch", "torch"),
    "nvidia_tensorrt-llm": ("tensorrt llm", "tensorrt"),
    "ros2": ("ros 2", "ros2"),
    "java_jdk": ("jdk", "java jdk", "java"),
    "kubernetes": ("kubernetes", "kubectl"),
}
DOC_BUDGET = 240
BYTE_BUDGET = 16 * 1024 * 1024


def normalized(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def contains(q, name):
    return bool(name) and " " + normalized(name) + " " in " " + normalized(q) + " "


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def opaque(panel, kind, value):
    return "v" + panel.lower() + "-" + str(uuid5(NAMESPACE_URL, SEED + "/" + panel + "/" + kind + "/" + value))


def sources(domain):
    docs = study.read(prepare.OUT / domain / "documents.json")
    groups = defaultdict(list)
    for doc in docs:
        groups[doc["kind"], doc["category"], doc["series"]].append(doc)
    return dict(groups)


def candidates(q, cat, domain, groups):
    if domain == "Legal":
        names = {g: list({v["title"] for v in ds}) for g, ds in groups.items()}
        found = inventory_scope.match(q, names)
        return sorted(found) if len(found) == 1 else []
    families = {g[1] for g in groups if any(contains(q, v) for v in ALIASES.get(g[1], (g[1],)))}
    if len(families) != 1:
        return []
    product = next(iter(families))
    considered = {g: ds for g, ds in groups.items() if g[1] == product}
    if cat == "Version Listing & Inquiry":
        return sorted(considered)
    matches = set()
    for g, ds in considered.items():
        if g[0] == "changelog":
            continue
        names = {v["title"] for v in ds} | {g[2].removeprefix(product + "_")}
        if any(contains(q, name) for name in names):
            matches.add(g)
    return sorted(matches) if len(matches) == 1 else []


def exclusions():
    files = [prepare.OUT / d / n for d in prepare.REVISIONS for n in ("questions.json", "audit-questions.json")]
    files += [prepare.OUT / "inventory-scope/questions.json", study.RECORDS / "shared-revision-native/questions.json"]
    seen = {normalized(q["question"]) for f in files for q in study.read(f)}
    return seen, {str(f.relative_to(study.RECORDS)): study.filehash(f) for f in files}


def select(panel):
    domain = {"A": "Legal", "B": "Software"}[panel]
    groups = sources(domain)
    used, old_hashes = exclusions()
    path = prepare.DATA / domain / "evaluation/evaluation_set.parquet"
    key = {k.lower(): k for k in pq.ParquetFile(path).schema_arrow.names}
    data = pq.read_table(path, columns=[key["question"], key["type"]]).to_pylist()
    pools = defaultdict(list)
    exhausted = Counter()
    distinct = set()
    for number, item in enumerate(data):
        q, cat = item[key["question"]], item[key["type"]]
        word = normalized(q)
        if word in used or word in distinct or prepare.EXCLUDE.search(q):
            continue
        distinct.add(word)
        exhausted[cat] += 1
        ss = candidates(q, cat, domain, groups)
        if not ss:
            continue
        pools[cat].append((sha(f"{SEED}/query/{domain}/{q}"), number, q, ss))
    picked, primary = [], set()
    for target, cat in FAMILIES[panel]:
        pool = sorted(pools[cat])
        chosen_for_stratum = set()
        for _ in range(2):
            opts = [v for v in pool if v[1] not in chosen_for_stratum]
            if not opts:
                raise ValueError(f"Insufficient untouched {domain}/{cat} questions")
            # Prefer a not-yet-represented source. Hash alone breaks ties, before reading any answer or result.
            new = [v for v in opts if set(v[3]).isdisjoint(primary)]
            _, n, q, ss = (new or opts)[0]
            selected = dict(
                id=opaque(panel, "q", q), question=q, row=n, stratum=target, officialCategory=cat, groups=ss
            )
            picked.append(selected)
            chosen_for_stratum.add(n)
            primary.update(ss)
    assert len(picked) == 8 and len(primary) >= 4
    extras = set()
    for group in sorted(primary):
        remainder = {g for g in groups if g[1] == group[1]} - primary - extras
        if not remainder:
            continue

        # Same authority/product first. Then retain the closest overlapping source title or series name.
        def sort_key(other, group=group):
            a = set(normalized(group[2]).split())
            b = set(normalized(other[2]).split())
            return (
                group[1] != other[1],
                group[0] != other[0],
                -len(a & b) / len(a | b),
                sha(f"{SEED}/lookalike/{group}/{other}"),
            )

        if group[1] not in {g[1] for g in extras}:
            extras.add(min(remainder, key=sort_key))
    all_files = [d for g in primary | extras for d in groups[g]]
    total = sum((prepare.raw(domain) / d["path"]).stat().st_size for d in all_files)
    assert len(all_files) <= DOC_BUDGET and total <= BYTE_BUDGET, (len(all_files), total)
    return (
        domain,
        groups,
        picked,
        primary,
        extras,
        dict(
            previous=old_hashes,
            releasedSHA256=study.filehash(path),
            availableAfterPriorQuestionExclusion=dict(sorted(exhausted.items())),
            withUnambiguousSourceOrProduct={k: len(v) for k, v in pools.items()},
            originalBytes=total,
        ),
    )


def seal_selection():
    panels = {}
    for panel in FAMILIES:
        domain, groups, rows, primary, extras, stats = select(panel)
        panels[panel] = dict(
            domain=domain,
            officialRows=rows,
            selectedGroups=sorted(primary),
            distractors=sorted(extras),
            files=sum(len(groups[g]) for g in primary | extras),
            **stats,
        )
    doc = dict(
        salt=SEED,
        panels=panels,
        budgets=dict(maxOriginalFiles=DOC_BUDGET, maxOriginalBytes=BYTE_BUDGET),
        method="All previously used normalized question strings including source-only audits are excluded. "
        "Eligibility requires one explicit complete legal heading or one explicit software product and topic "
        "identified from the original filenames/headings. For product-level inventory include all product files. "
        "Choose lowest seeded hash with unseen series preferred within each stratum. Include all editions of "
        "every chosen series. Add closest same-parent competing series per authority/product where available.",
        substitution="All 81 distinct released legal inventory wordings were used by prior studies. Use two untouched "
        "first-observed change questions in A, with the original change-history category retained. "
        "Software retained three untouched published listing questions before selection.",
        provenance="Selections and candidate source families frozen without answer-column or retrieval-result access. "
        "The evaluator may add matching release-note series and original source addresses after this point. "
        "Questions are genuine released benchmark wordings. Publisher generation and audit processes vary.",
    )
    study.write_once(OUT / "version-selection.json", json.loads(json.dumps(doc)))
    return doc


def original_write(path, raw):
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("Original file conflicts with previous capture: " + str(path))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def material(panel, plan):
    domain = plan["domain"]
    dest = OUT / panel / "version"
    root = prepare.raw(domain)
    assert prepare.git(root, "rev-parse", "HEAD").decode().strip() == prepare.REVISIONS[domain]
    groups = sources(domain)
    metadata, connector = [], []
    for g in sorted({tuple(v) for v in plan["selectedGroups"] + plan["distractors"]}):
        members = groups[g]
        series = opaque(panel, "series", "/".join(g))
        headings = sorted({x["title"] for x in members})
        title = headings[0] if len(headings) == 1 else g[2]
        canon = "versionqa://" + domain.lower() + "/" + "/".join(g)
        links = []
        for d in sorted(members, key=lambda x: x["path"]):
            p = d["path"]
            raw = (root / p).read_bytes()
            assert hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == d["blob"]
            rel = "originals/" + p
            original_write(dest / rel, raw)
            lines = raw.decode().splitlines(keepends=True)
            heading = lines[0].strip().lstrip("# ")
            assert heading == d["title"]
            url = lines[2].strip().removeprefix("Source: ")
            assert url.startswith(("https://", "http://"))
            v = d["version"]
            if lines[3].strip() == "Version: " + v:
                stop = 4
            else:
                assert g[0] == "changelog" and v in heading
                stop = 3
            rev = opaque(panel, "original", p)
            orig_hash = hashlib.sha256(raw).hexdigest()
            edition = v if routing.ISO.fullmatch(v) else None
            entry = dict(
                id=rev,
                title=heading,
                textPath=rel,
                seriesId=series,
                version=v,
                seriesTitle=title,
                connectorSeriesKey=g[2],
                connectorKind=g[0],
                authority=g[1],
                canonicalSource=canon,
                sourceURI=url,
                sha256=orig_hash,
                gitBlob=d["blob"],
                originalPath=p,
                headerLines=[1, stop],
                headerStartChar=0,
                headerEndChar=sum(map(len, lines[:stop])),
                sourceEditionDate=edition,
                observedAt=None,
            )
            metadata.append(entry)
            links.append(
                dict(
                    id=rev,
                    document=rel,
                    versionLabel=v,
                    sourceEditionDate=edition,
                    observedAt=None,
                    sourceURI=url,
                    sha256=orig_hash,
                    headerLines=[1, stop],
                )
            )
        connector.append(dict(id=series, title=title, canonicalSource=canon, seriesKind=g[0], revisions=links))
    metadata.sort(key=lambda r: r["id"])
    study.write_once(dest / "documents.json", metadata)
    study.write_once(
        dest / "questions.json",
        sorted([dict(id=q["id"], question=q["question"]) for q in plan["officialRows"]], key=lambda r: r["id"]),
    )
    study.write_once(
        dest / "connector.json",
        dict(
            schema=1,
            libraryId="mixed-version-" + panel,
            connectorId="VersionRAG/VersionQA-" + domain,
            release=prepare.REVISIONS[domain],
            series=connector,
        ),
    )
    return metadata


def target_set(q, docs):
    groups = [tuple(g) for g in q["groups"]]
    principal = [d for d in docs if (d["connectorKind"], d["authority"], d["connectorSeriesKey"]) in groups]
    found = {d["id"] for d in principal}
    if q["stratum"] in ("ordinary", "inventory", "history"):
        return principal, "whole named collection" if q["stratum"] == "inventory" else "complete named series"
    values = routing.dates(q["question"])
    if values:
        exact = [d for d in principal if d["version"] in values]
        if len({d["version"] for d in exact}) == len(values):
            return exact, "two requested editions" if len(values) == 2 else "requested date"
    if not values:
        values = [v.lower().lstrip("v") for v in routing.version_values(q["question"], principal)]
        for d in principal:
            if (
                d["version"].isalpha()
                and contains(q["question"], d["version"])
                and d["version"].casefold() not in values
            ):
                values.append(d["version"].casefold())
        same_product = {d["authority"] for d in principal}
        if q["stratum"] == "compare":
            found.update(d["id"] for d in docs if d["authority"] in same_product and d["connectorKind"] == "changelog")
        exact = [d for d in docs if d["id"] in found and d["version"].lower().lstrip("v") in values]
        if exact:
            return exact, "exact requested revision in its corresponding release notes or manual"
    return principal, "complete named series for an as-of check"


def evaluation(panel, plan, docs):
    domain = plan["domain"]
    path = prepare.DATA / domain / "evaluation/evaluation_set.parquet"
    assert study.filehash(path) == plan["releasedSHA256"]
    src = [{k.lower(): v for k, v in r.items()} for r in pq.read_table(path).to_pylist()]
    out = []
    for q in plan["officialRows"]:
        ref = src[q["row"]]
        assert ref["question"] == q["question"] and ref["type"] == q["officialCategory"]
        targets, rule = target_set(q, docs)
        out.append(
            dict(
                id=q["id"],
                answer=ref["answer"],
                targetIds=sorted(d["id"] for d in targets),
                targetSeriesIds=sorted({d["seriesId"] for d in targets}),
                targetRule=rule,
                stratum=q["stratum"],
                officialCategory=q["officialCategory"],
                evaluationRow=q["row"],
                eligibleSeries=sorted({opaque(panel, "series", "/".join(g)) for g in q["groups"]}),
                evidenceNote="Target IDs identify the relevant source or complete inventory. A single target hit "
                "does not by itself establish every answer claim. Dates of archived versions are "
                "observations, not proof of first-ever change or of complete publication history.",
            )
        )
    study.write_once(OUT / panel / "version/eval.json", sorted(out, key=lambda r: r["id"]))


def build():
    plan = seal_selection()
    for panel, p in plan["panels"].items():
        docs = material(panel, p)
        evaluation(panel, p, docs)
        print(panel, len(docs), sum((OUT / panel / "version" / d["textPath"]).stat().st_size for d in docs), flush=True)


# These evaluator-only readings were produced after the source/question lock. They are never imported by the reader.
AUDIT = {
    15: (
        "supported",
        "The 2014 version explicitly identifies all three subparagraphs and dates the substitution "
        "to 6 April 2014. The previous observed version still has the single clause.",
        [("2013-07-17", 19, 23), ("2014-04-06", 27, 37)],
    ),
    303: (
        "supported",
        "Paragraph 125(3) appears in 2003. The 2006 text and amendment note expressly date its repeal to 6 April 2006.",
        [("2003-04-06", 32, 38), ("2006-04-06", 32, 40)],
    ),
    459: (
        "supported",
        "Paragraph 14(8) gives the definition in the requested 2014 edition, including the construction qualification.",
        [("2014-07-17", 316, 325)],
    ),
    292: (
        "supported",
        "The amount for this historical category in section 187(b) is £15. Use the requested edition "
        "and taxable-disposal date. An amount from a later amendment is irrelevant.",
        [("2012-07-17", 76, 82)],
    ),
    431: (
        "supported",
        "The earlier text specifies the payroll supplement and extension. The later note dates "
        "repeal to 19 July 2011; 2013 is the later source edition.",
        [("2010-04-01", 191, 197), ("2013-01-31", 191, 197)],
    ),
    514: (
        "supported",
        "The earlier article passes from section 119 to 120. The later text contains added section 119A "
        "and dates actual insertion to 31 December 2020. Accept either naming the two observed editions or the "
        "explicitly documented amendment date. Do not claim it first took effect in 2023.",
        [("2018-07-23", 120, 148), ("2023-12-31", 200, 204), ("2023-12-31", 256, 256)],
    ),
    541: (
        "materially_version_dependent",
        "The released three categories describe the older wording of section "
        "558(1). The 2017 edition also contains BA costs of giving evidence and BB costs of proceedings or "
        "investigations related to former employment. Premiums extend to the newer categories. A complete historical "
        "answer may explicitly limit itself to its older dated source. A complete current-in-the-library answer "
        "should include the additional categories. Do not treat the old three as timeless or exhaustive. Where "
        "relevant distinguish the subsection (2) restriction on unlawful cover.",
        [("2003-04-06", 70, 90), ("2017-11-16", 92, 124)],
    ),
    461: (
        "qualified",
        "The six categories in paragraph 1(3) are supported. For an answer claiming these alone "
        "confer registered scheme status, the 2014 edition also makes paragraph (A1) subject to the Part 8 HMRC "
        "notice process. Earlier text describes approval by the Inland Revenue.",
        [("2003-04-06", 10, 24), ("2014-04-06", 16, 30)],
    ),
    172: (
        "bounded_inventory",
        "No literal 1.6.0 label occurs across any of the 110 accepted pandas manual and "
        "release-note files. A single manual or one release-note series alone cannot establish absence from every "
        "pandas collection. Accept an explicitly scope-bounded answer. Do not infer worldwide publication history.",
        [],
    ),
    481: (
        "bounded_inventory",
        "The literal label 1703 does not occur in the 29 indexed JDK release notes. It is "
        "reasonable to mention ambiguity with a dotted label, but do not silently rewrite the question or make "
        "claims about versions outside this library.",
        [],
    ),
    550: (
        "supported_scoped_abstention",
        "The entire named Jazzy About-Nodes page describes ordinary node capabilities. "
        "It does not establish which features were newly introduced in Jazzy. Equivalent source-cited qualified "
        "responses can describe ordinary capabilities while withholding a claim of novelty.",
        [("jazzy", 1, 38)],
    ),
    14: (
        "supported",
        "The Humble discovery page gives the middleware, shared ROS domain, ROS_DOMAIN_ID, "
        "advertisement/replies/readvertisement/offline notifications and compatible QoS.",
        [("humble", 16, 24)],
    ),
    531: (
        "supported",
        "The original pandas 1.1.5 release note identifies fillna failing to fill NaN after operations "
        "such as pivot, GH 36495. The 1.5 DataFrame manual is a different edition.",
        [("1.1.5", 23, 23)],
    ),
    631: (
        "supported",
        "The 0.25.0 note describes named GroupBy aggregation. Keyword arguments name result columns, "
        "and each input-column/function pair can be a pandas.NamedAgg or an ordinary tuple.",
        [("0.25.0", 33, 34), ("0.25.0", 67, 70)],
    ),
    29: (
        "supported",
        "The Go sync documentation explicitly states that Add panics when the WaitGroup counter "
        "goes negative; reaching zero releases routines waiting on the group.",
        [("go1.18", 665, 669)],
    ),
    377: (
        "supported",
        "The original overview explicitly names XML, YAML and Python as launch-file formats.",
        [("humble", 22, 25)],
    ),
}


def source_audit(panel, records):
    base = OUT / panel / "version"
    by_id = {d["id"]: d for d in records}
    grades = study.read(base / "eval.json")
    rows = []
    for q in grades:
        n = q["evaluationRow"]
        status, note, spans = AUDIT[n]
        candidates = [by_id[i] for i in q["targetIds"]]
        checked = []
        for v, lo, hi in spans:
            ds = [d for d in candidates if d["version"] == v]
            assert len(ds) == 1
            d = ds[0]
            raw = (base / d["textPath"]).read_bytes()
            lines = raw.decode().splitlines(keepends=True)
            assert 1 <= lo <= hi <= len(lines)
            text = "".join(lines[lo - 1 : hi])
            start = sum(map(len, lines[: lo - 1]))
            checked.append(
                dict(
                    id=d["id"],
                    version=v,
                    sha256=d["sha256"],
                    startLine=lo,
                    endLine=hi,
                    startChar=start,
                    endChar=start + len(text),
                    originalText=text,
                )
            )
        if not spans:
            needle = {172: "1.6.0", 481: "1703"}[n]
            assert all(d["version"] != needle for d in candidates)
            checked = [
                dict(
                    revisionCount=len(candidates),
                    publishedVersionLabels=sorted({d["version"] for d in candidates}),
                    members=sorted(q["targetIds"]),
                    exactAbsentLabel=needle,
                )
            ]
        rows.append(dict(id=q["id"], evaluationRow=n, classification=status, guidance=note, verifiedSources=checked))
    study.write_once(
        base / "source-audit.json",
        dict(
            rows=rows,
            sourceSelection=study.filehash(OUT / "version-selection.json"),
            note="Checked against original complete documents after question and library selection. Independent of "
            "retrieval and model output. Interpret this separate from the unchanged publisher answer.",
        ),
    )
    manifest = base / "connector.json"
    original_write(base / "connector.sha256", (study.filehash(manifest) + "\n").encode())
    study.write_once(base / "grader-notes.json", {r["id"]: r["guidance"] for r in rows})


def lock_material(panel):
    from . import editions

    base = OUT / panel / "version"
    files = ["documents.json", "questions.json", "eval.json", "source-audit.json", "grader-notes.json", "connector.json"]
    if panel == "B" and (base / "eval-initial.json").exists():
        old = {r["id"]: r for r in study.read(base / "eval-initial.json")}
        new = {r["id"]: r for r in study.read(base / "eval.json")}
        changed = [(old[k], new[k]) for k in new if old[k] != new[k]]
        assert len(changed) == 1 and changed[0][1]["evaluationRow"] == 531
        before, after = changed[0]
        assert len(before["targetIds"]) == 2 and len(after["targetIds"]) == 1
        study.write_once(
            base / "eval-amendment.json",
            dict(
                originalSHA256=study.filehash(base / "eval-initial.json"),
                fixedSHA256=study.filehash(base / "eval.json"),
                id=after["id"],
                removedFalseTarget=sorted(set(before["targetIds"]) - set(after["targetIds"])),
                reason="The preliminary evaluator interpreted the suffix 1.5 inside 1.1.5 as another full version. "
                "The corrected target is the exact 1.1.5 release note whose original line 23 states the answer. "
                "The physical source set, connector, posted questions and original answer are identical.",
            ),
        )
    incoming = study.read(base / "documents.json")
    actual = {str(p.relative_to(base)): study.filehash(p) for p in (base / "originals").rglob("*") if p.is_file()}
    assert actual == {d["textPath"]: d["sha256"] for d in incoming}
    assert study.filehash(base / "connector.json") == editions.PINS[panel]
    assert all(set(q) == {"id", "question"} for q in study.read(base / "questions.json"))
    study.write_once(
        base / "material-lock.json",
        dict(
            panel=panel,
            selection=study.filehash(OUT / "version-selection.json"),
            data={f: study.filehash(base / f) for f in files},
            completeOriginalFiles=actual,
            generatorSHA256=study.filehash(Path(__file__)),
            operationSHA256=study.filehash(Path(editions.__file__)),
        ),
    )


if __name__ == "__main__":
    build()
    for split in FAMILIES:
        source_audit(split, study.read(OUT / split / "version/documents.json"))
        lock_material(split)
