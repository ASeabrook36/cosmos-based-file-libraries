"""Run two real financial question panels with fixed answerers and double-blind source-grounded marking."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numeric_table_opportunity as numeric
import study

from demo.library_transfer.public_panel.prepare import norm, order
from demo.library_transfer.reader.engine import tokens

STAGE = "native-financial-rows"
OUT = study.root_for(STAGE)
FIXTURE = study.root_for("native-financial-fixture")
ORIGINAL = Path("/private/tmp/library-public-bench/tatqa.json")
SAMPLING = "native-financial-rows/source-sampled/20261206/v1"
ARMS = {
    "table_first160": ("whole_else_raw", 160),
    "ranked_rows160": ("ranked_rows", 160),
    "table_first900": ("whole_else_raw", 900),
}
INSTRUCTION = (
    "Answer this financial-report question using only the supplied original source. Calculate with the figures "
    "shown. Give the signed result, applicable units, the compared periods or categories, and the two source values "
    "supporting the calculation. Cite their original source rows or file lines and any headers that establish their "
    "meaning. In this one source file, original grid row R1 is file line L2, R2 is L3, and so on. "
    "File and line citations or R-number citations are accepted. If evidence is missing, say which part is missing. "
    "Give a concise answer. No external tools or sources."
)
RULES = (
    study.RULES
    + "\nAll cards use the same source-normalized evidence and the same one-file row/line convention. Original "
    "R1 is file line L2. Recognize file:Lx, file:Lx-Ly, and unique original R-number citations. Accept an exact or "
    "sensibly rounded numeric answer and equivalent amounts after unit conversion. For full support require the "
    "answer's locations to ground the signed calculation, requested scale, both inputs, and their relevant periods or "
    "categories. A bare answer or a citation to a document title alone cannot supply the two operands. Distinguish "
    "percentage-point differences from relative percent change. Ignore cosmetic spelling, spacing, and surplus exact "
    "decimal digits. An unavailable unit is a legitimate limitation yet cannot count as supplying a required fact."
)


def hash_text(s):
    return hashlib.sha256(s.encode()).hexdigest()


def select(cases, source_hashes, label):
    grouped = defaultdict(list)
    for q in cases:
        grouped[q["document"]].append(q)
    docs = sorted(grouped, key=lambda d: source_hashes[d])
    chosen = []
    for i in range(12):
        candidates = docs[i * len(docs) // 12 : (i + 1) * len(docs) // 12]
        doc = min(candidates, key=lambda d: hash_text(SAMPLING + "/" + label + "/table/" + source_hashes[d]))
        chosen.append(min(grouped[doc], key=lambda q: hash_text(SAMPLING + "/" + label + "/question/" + q["id"])))
    assert len({q["document"] for q in chosen}) == 12
    return chosen


def raw_lines(view, name, lines):
    expr = re.compile(r"^\[" + re.escape(name) + r":L(\d+)-L(\d+)\]$", re.M)
    ms = list(expr.finditer(view))
    assert ms and ms[0].start() == 0
    chunks = []
    for i, m in enumerate(ms):
        body = view[m.end() : ms[i + 1].start() if i + 1 < len(ms) else len(view)].strip("\n").splitlines()
        lo, hi = map(int, m.groups())
        assert len(body) == hi - lo + 1, (name, lo, hi, body)
        for line, text in enumerate(body, lo):
            a = lines[line - 1].find(text)
            assert a >= 0, (line, text)
            chunks.append((line, a, a + len(text), text))
    return chunks


def view_record(view, name, lines, grid, spans, sha):
    text = view["text"]
    mask = {tuple(k) for k in view["visibleSourceCells"]}
    src = []
    extras = []
    if view["arm"] == "ranked_rows":
        chunks = [(*spans[k], grid[k[0]][k[1]]) for k in sorted(mask)]
    else:
        chunks = raw_lines(text, name, lines)
    for line, lo, hi, t in chunks:
        assert lines[line - 1][lo:hi] == t and t in text
        src.append(
            dict(
                document=name,
                start_line=line,
                end_line=line,
                start_char=lo,
                end_char=hi,
                text=t,
                source_sha256=sha,
                citation=f"{name}:L{line}",
            )
        )
        if line < 2 or line > len(grid) + 1:
            extras.append((line, t))
        elif view["arm"] != "ranked_rows":
            r = line - 2
            for c, cell in enumerate(grid[r]):
                _, a, b = spans[r, c]
                if a < hi and b > lo and cell and (r, c) not in mask:
                    extras.append((line, lines[line - 1][max(a, lo) : min(b, hi)]))
    visible = defaultdict(list)
    for r, c in sorted(mask):
        visible[r + 2].append(f"C{c + 1}={grid[r][c]}")
    for line, t in extras:
        visible[line].append(t)
    canonical = "\n".join(
        f"[{name}:L{n}] " + (f"R{n - 1} " if 2 <= n <= len(grid) + 1 else "") + " | ".join(cells)
        for n, cells in sorted(visible.items())
    )
    result = dict(text=text, sources=src, tokens=tokens(text), neutralEvidence=canonical)
    study.check_sources(result, {name: (sha, lines)}, view["cap"])
    assert result["tokens"] == view["tokens"]
    return result


def freeze():
    assert study.filehash(ORIGINAL) == numeric.SOURCE_SHA
    src = {s["table"]["uid"]: s for s in json.loads(ORIGINAL.read_bytes())}
    orig = {}
    for uid, s in src.items():
        g, sp, ls = numeric.source_grid(s["table"]["table"])
        lines = ["# Financial statement " + uid[:8], *ls, *[norm(p["text"]) for p in s["paragraphs"]]]
        orig[uid] = (g, sp, lines, hash_text("\n".join(lines) + "\n"))
    source_hashes = {u: v[3] for u, v in orig.items()}
    fixture_gold = []
    packets = []
    picks = []
    seals = [Path(__file__), Path(numeric.__file__)]
    for label, stage, oracle in [
        (
            "subtraction",
            "typed-table-subtraction",
            study.root_for("numeric-table-opportunity") / "source-opportunity.json",
        ),
        ("relativeChange", "typed-table-percent", study.root_for("typed-table-percent") / "coordinate-oracle.json"),
    ]:
        parent = study.root_for(stage)
        candidates = study.read(oracle)["questions"]
        selected = select(candidates, source_hashes, label)
        views = {(v["id"], v["arm"], v["cap"]): v for v in study.read(parent / "view-answers.json")}
        assert study.filehash(parent / "view-answers.json") == study.read(parent / "view-lock.json")["viewsSHA256"]
        seals.extend([parent / "view-lock.json", parent / "design.json", oracle])
        for q in selected:
            uid = q["document"]
            g, sp, lines, sha = orig[uid]
            name = "finance-" + order("finance", uid)[:10] + ".md"
            source = FIXTURE / "corpus" / name
            source.parent.mkdir(parents=True, exist_ok=True)
            if not source.exists():
                source.write_text("\n".join(lines) + "\n")
            assert study.filehash(source) == sha
            h = numeric.heading_count(g)
            refs = []
            for r, c in q["zeroBasedSourceCells"]:
                headers = [g[n][c] for n in range(h) if c < len(g[n]) and g[n][c]]
                refs.append(f"{g[r][c]} in original row R{r + 1} ({g[r][0]}), column C{c + 1} ({', '.join(headers)})")
            scale = q["officialScale"] or "as reported in the source"
            if label == "subtraction" and scale == "percent":
                scale = "percentage points for subtraction of rates, or the equivalent explicitly explained difference"
            facts = [
                f"Give the signed result {q['officialAnswer']} and the applicable reported units ({scale}).",
                "Ground the two compared quantities, their periods or categories, and the calculation in the source: "
                + " and ".join(refs)
                + ". The original derivation is "
                + q["officialFormula"]
                + ".",
            ]
            fixture_gold.append(
                dict(
                    id=q["id"],
                    genre=label,
                    kind=label,
                    question=q["question"],
                    answer=f"{q['officialAnswer']} {scale}",
                    facts=[{"text": t, "evidence": []} for t in facts],
                )
            )
            row = dict(id=q["id"], genre=label, kind=label, question=q["question"])
            for arm, (source_arm, cap) in ARMS.items():
                row[arm] = view_record(views[q["id"], source_arm, cap], name, lines, g, sp, sha)
            packets.append(row)
            picks.append(dict(id=q["id"], genre=label, document=name, upstream=uid, sourceSHA256=sha))
    assert len(picks) == 24 and len({p["document"] for p in picks}) == 24
    study.write_once(FIXTURE / "gold.json", fixture_gold)
    study.write_once(
        FIXTURE / "sample.json",
        dict(
            seed=SAMPLING,
            method="12 equally sized source SHA256 strata per operation, "
            "minimum independently salted document hash per stratum and question hash per document.",
            rows=picks,
        ),
    )
    args = SimpleNamespace(stage=STAGE, arms=list(ARMS), cap=900, seal_file=seals, reuse_baselines=None)
    study.design(args, OUT, FIXTURE)
    study.write_once(OUT / "packets.json", packets)
    study.write_once(
        OUT / "freeze.json",
        dict(designSHA256=study.filehash(OUT / "design.json"), packetsSHA256=study.filehash(OUT / "packets.json")),
    )
    print("Frozen", len(picks), "native table questions.", study.filehash(OUT / "freeze.json"), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["freeze", "answer", "grade", "verify-answers", "verify-grades"])
    p.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    a = p.parse_args()
    with (
        study.context(OUT, STAGE),
        patch.object(study.native, "INSTRUCTION", INSTRUCTION),
        patch.object(study, "RULES", RULES),
    ):
        if a.action == "freeze":
            freeze()
        elif a.action in {"answer", "verify-answers"}:
            study.answers(OUT, STAGE, a.action == "answer", a.workers)
        else:
            study.grades(
                OUT, a.action == "grade", a.workers, visible_evidence=lambda r, q: q[r["arm"]]["neutralEvidence"]
            )
