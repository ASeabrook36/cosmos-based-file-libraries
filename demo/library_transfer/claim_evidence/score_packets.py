"""Replay two sealed FEVEROUS source panels and apply the prospectively specified promotion rule."""

import argparse
import gzip
import hashlib
import json
import time
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.claim_evidence import page, promotion, scoring
from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

PACKAGE = Path(__file__).parent
ROOT = study.root_for("claim-evidence")
OUT = study.root_for("claim-evidence-scoring")
ARMS = {*promotion.ORDINARY, *promotion.ABLATIONS, promotion.CANDIDATE}


def nfc(text):
    return unicodedata.normalize("NFC", text)


def sha_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def write_gz(path, value):
    blob = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    if path.exists():
        assert gzip.decompress(path.read_bytes()) == blob
    else:
        tmp = path.with_suffix(".pending")
        tmp.write_bytes(gzip.compress(blob, compresslevel=4, mtime=0))
        tmp.replace(path)


def normalized_claim(original):
    """Normalize only the transport representation, preserving the original key in its own sealed file."""
    alternatives = []
    changed = Counter()
    for s in original["evidence"]:
        content = [nfc(x) for x in s["content"]]
        changed["contentOccurrences"] += sum(a != b for a, b in zip(s["content"], content, strict=True))
        context = {}
        for k, v in s["context"].items():
            key = nfc(k)
            values = [nfc(x) for x in v]
            changed["contextOwnerOccurrences"] += int(k != key)
            changed["contextValueOccurrences"] += sum(x != y for x, y in zip(v, values, strict=True))
            if key in context:
                raise ValueError("Multiple original context owners collapse under NFC")
            context[key] = values
        if len(set(content)) != len(set(s["content"])):
            raise ValueError("Different original evidence elements collapse under NFC")
        alternatives.append({**s, "content": content, "context": context})
    return {**original, "evidence": alternatives}, changed


def build_receipt_index(base, available):
    projections = []
    actual = set()
    physical = study.read(base / "library.json")
    for doc in physical:
        data = gzip.decompress((base / "sources" / (doc["sha256"] + ".json.gz")).read_bytes())
        assert hashlib.sha256(data).hexdigest() == doc["sha256"]
        body = page.build(json.loads(data))
        title = body["title"]
        spans = sorted(
            (v["start"], v["end"], nfc(title + "_" + i)) for i, v in body["elements"].items() if v["end"] > v["start"]
        )
        assert all(a >= 0 and a < b <= len(body["text"]) for a, b, _ in spans)
        assert all(prior[1] <= cur[0] for prior, cur in zip(spans, spans[1:], strict=False))
        assert nfc(title + "_title") in {v[2] for v in spans}
        actual.update(z[2] for z in spans)
        projections.append((title, body["text"], spans, [s[1] for s in spans]))
    if available != actual:
        raise ValueError("The declared available IDs do not match the original hash-bound projected source elements")
    return projections


def verify_packet(projections, packet, cap):
    parts = []
    seen = set()
    intervals = defaultdict(list)
    total_chars = 0
    for j, ranges in enumerate(packet["blocks"], 1):
        assert ranges and len({r[0] for r in ranges}) == 1
        d = ranges[0][0]
        assert isinstance(d, int) and 0 <= d < len(projections)
        title, text, _, _ = projections[d]
        body = []
        for _, a, b in ranges:
            assert 0 <= a < b <= len(text)
            body.append(text[a:b])
            total_chars += b - a
            intervals[d].append((a, b))
        seen.add(nfc(title + "_title"))
        parts.append(f"[S{j}] {title}\n" + "\n".join(body))
    rendered = "\n\n".join(parts)
    assert sha_text(rendered) == packet["sha256"]
    assert total_chars == packet["sourceChars"] and tokens(rendered) == packet["sourceTokens"] <= cap
    # Count how much of each literal element the union of original offsets covers. The independent
    # end-offset search includes any element beginning before the opening and ending inside it.
    touched = set()
    for doc, spans in intervals.items():
        windows = []
        for a, b in sorted(spans):
            if windows and a <= windows[-1][1]:
                windows[-1] = (windows[-1][0], max(windows[-1][1], b))
            else:
                windows.append((a, b))
        elements, ends = projections[doc][2:]
        for a, b in windows:
            i = bisect_right(ends, a)
            while i < len(elements):
                lo, hi, ident = elements[i]
                if lo >= b:
                    break
                touched.add(ident)
                if a <= lo and hi <= b:
                    seen.add(ident)
                i += 1
    assert sorted(seen) == packet["visible"] and sorted(touched - seen) == packet["partial"]
    return dict(
        visible=seen,
        partial=touched - seen,
        sourceTokens=packet["sourceTokens"],
        sourceChars=total_chars,
        retrievalMs=packet["retrievalMs"],
    )


def freeze():
    OUT.mkdir(exist_ok=True)
    keep = [
        PACKAGE / k
        for k in (
            "scoring.py",
            "promotion.py",
            "score_packets.py",
            "release_audit.py",
            "test_scoring.py",
            "protocol.md",
        )
    ]
    keep += [ROOT / "selection-lock.json", OUT / "official-release-audit.json"]
    study.write_once(
        OUT / "evaluation-lock.json",
        dict(
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in keep},
            candidate=promotion.CANDIDATE,
            ordinary=list(promotion.ORDINARY),
            diagnostic=list(promotion.ABLATIONS),
            primaryCap=900,
            contentSubset="Any complete nonempty original alternative. NEI annotations are scored for exposure.",
            strict="The very same alternative plus the union of every original per-item context reference.",
            source="https://fever.ai/dataset/feverous.html",
            task="https://fever.ai/2021/task.html",
        ),
    )


def run():
    freeze()
    complete = {p: ROOT / p / "search" / "complete.json" for p in "AB"}
    if not all(f.is_file() for f in complete.values()):
        raise RuntimeError("Both sealed completion manifests must exist before opening either panel")
    library_lock = study.read(ROOT / "libraries-lock.json")["panels"]
    selection_lock = study.read(ROOT / "selection-lock.json")["panels"]
    scored_inputs = defaultdict(list)
    normalization = {}
    input_hashes = {}
    resource = {}
    total = 0
    for p in "AB":
        base = ROOT / p
        dest = base / "search"
        done = study.read(complete[p])
        assert study.filehash(base / "library.json") == library_lock[p]["library"]
        expected_key = selection_lock[p]["files"]["eval/claims.json"]
        assert study.filehash(base / "eval" / "claims.json") == expected_key
        assert study.filehash(dest / "index-lock.json") == done["code"]
        assert study.filehash(dest / "available.json.gz") == done["available"]
        raw = study.read(base / "eval" / "claims.json")
        assert len(raw) == 120 and set(done["questions"]) == {r["id"] for r in raw}
        observed = read_gz(dest / "available.json.gz")
        available = frozenset(observed)
        assert len(available) == len(observed) and all(x == nfc(x) for x in available)
        pages = build_receipt_index(base, available)
        assert len(pages) == done["sourceDocuments"]
        resource[p] = {
            k: done[k]
            for k in (
                "index",
                "indexBuildSeconds",
                "parserSeconds",
                "storedCompressedUnitMapBytes",
                "rawSourceBytes",
                "sourceDocuments",
            )
        }
        normalization[p] = Counter()
        input_hashes[p] = dict(
            complete=study.filehash(complete[p]),
            rawClaimKey=expected_key,
            available=done["available"],
            indexLock=done["code"],
        )
        for src in raw:
            i = src["id"]
            claim, changes = normalized_claim(src)
            normalization[p].update(changes)
            normalization[p]["changedClaims"] += int(any(changes.values()))
            path = dest / (i + ".json.gz")
            assert study.filehash(path) == done["questions"][i]
            views = read_gz(path)
            assert views["id"] == i and set(views["cases"]) == {"160", "900"}
            for cap, arm_views in views["cases"].items():
                assert set(arm_views) == ARMS
                condition = {a: verify_packet(pages, v, int(cap)) for a, v in arm_views.items()}
                total += len(condition)
                scored_inputs[int(cap)].append(
                    dict(id=i, panel=p, cluster=i, claim=claim, condition=condition, available=available)
                )
    all_gates = {}
    reports = {}
    for cap in (900, 160):
        scored = scoring.aggregate(scored_inputs[cap])
        rows = scored.pop("cases")
        gate = promotion.promotion({**scored, "cases": rows}, cap)
        all_gates[cap] = gate
        reports[cap] = scored
        write_gz(OUT / f"scored-{cap}.json.gz", rows)
    study.write_once(
        OUT / "source-results.json",
        dict(
            lock=study.filehash(OUT / "evaluation-lock.json"),
            inputSHA256=input_hashes,
            sourceResources=resource,
            verifiedRenderedPackets=total,
            normalization=normalization,
            summary={str(k): v for k, v in reports.items()},
            promotion={str(k): v for k, v in all_gates.items()},
            caseSHA256={str(cap): study.filehash(OUT / f"scored-{cap}.json.gz") for cap in reports},
        ),
    )
    assert total == 2 * 120 * 2 * 7
    for cap, g in all_gates.items():
        for key in ("natural/A", "natural/B", "natural", "natural/sentence-only", "list", "sentences"):
            z = g["comparisons"][key]["withContextComplete"]
            print(cap, key, z["n"], z["methods"], flush=True)
        print(cap, "qualifies", g["qualifiesAtThisCap"], "promote", g["promote"], g["checks"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "run", "wait"))
    cmd = cli.parse_args().action
    if cmd == "freeze":
        freeze()
    else:
        if cmd == "wait":
            freeze()
            while not all((ROOT / p / "search" / "complete.json").is_file() for p in "AB"):
                time.sleep(25)
        run()
