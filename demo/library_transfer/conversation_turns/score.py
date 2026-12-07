"""Check the original target offsets, preserving source scope and the question sampling denominator."""

import gzip
import json
import re
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.eval import study

from .sources import LOCAL, OUT, digest, key

ARMS = ("flat190", "near190", "near425", "wholeIfFits", "parent5000", "speaker", "roleBlind", "displaced")
ORDINARY = ARMS[:5]


def spans(text, value, offset=0):
    if not value.strip():
        return []
    pieces = [re.escape(w) for w in value.strip().split()]
    return [
        (offset + m.start(), offset + m.end())
        for m in re.finditer(r"(?<!\w)" + r"\s+".join(pieces) + r"(?!\w)", text, re.I)
    ]


def marker(turn, page):
    words = list(re.finditer(r"\S+", page["text"][turn["body"] : turn["hi"]]))
    if words:
        return (turn["body"], turn["body"] + words[min(11, len(words) - 1)].end())


def targets(page, keydata):
    turns = defaultdict(list)
    for t in page["turns"]:
        turns[t["uid"]].append(t)
    result = []

    def record(t, interval, is_name):
        if not t["name"].strip():
            label = None
        else:
            label = (t["lo"], t["body"] - 2)
        context = marker(t, page) if is_name else None
        if is_name and not context:
            return
        result.append((interval, label, context))

    if keydata["family"] == "fiction":
        for a in keydata["gold"]:
            for t in turns[str(a["utterance_id"])]:
                if a["is_speaker"]:
                    for span in spans(t["name"], a["answer_text"], t["lo"]):
                        record(t, span, True)
                else:
                    matches = list(re.finditer(r"\S+", page["text"][t["body"] : t["hi"]]))
                    lo, hi = a["inner_start"], a["inner_end"]
                    if not 0 <= lo <= hi < len(matches):
                        continue
                    x, y = t["body"] + matches[lo].start(), t["body"] + matches[hi].end()
                    if " ".join(page["text"][x:y].casefold().split()) == " ".join(a["answer_text"].casefold().split()):
                        record(t, (x, y), False)
        return result, "unaligned"
    ids, gold = keydata["gold"]
    answers = [x.strip() for x in gold if x.strip() and x.strip().casefold() != "unanswerable"]
    if not answers:
        return [], "unanswerable"
    for uid in set(ids):
        for t in turns[uid]:
            for answer in answers:
                for span in spans(page["text"][t["body"] : t["hi"]], answer, t["body"]):
                    record(t, span, False)
                for span in spans(t["name"], answer, t["lo"]):
                    record(t, span, True)
    return result, "unaligned"


def covered(span, ranges):
    cursor, end = span
    for lo, hi in ranges:
        if lo > cursor:
            return False
        if hi > cursor:
            cursor = hi
        if cursor >= end:
            return True
    return False


def measures(target, blocks, doc):
    grouped = [sorted((a, b) for d, a, b in spans if d == doc) for spans in blocks]
    all_spans = sorted(span for g in grouped for span in g)
    body = any(covered(span, all_spans) for span, label, ctx in target)
    joined = any(
        label and covered(span, all_spans) and covered(label, all_spans) and (not ctx or covered(ctx, all_spans))
        for span, label, ctx in target
    )
    same = any(
        label and covered(span, ranges) and covered(label, ranges) and (not ctx or covered(ctx, ranges))
        for ranges in grouped
        for span, label, ctx in target
    )
    return body, bool(joined), bool(same)


def run():
    selection = study.read(OUT / "selection.json")
    data = {r["id"]: r for r in selection["selected"]}
    ledger = []
    inputs = {}
    costs = {}
    for panel in "AB":
        base = LOCAL / panel
        keys = {}
        for q in study.read(base / "questions.json"):
            gold = study.read(base / "key" / (key(q["id"]) + ".json"))
            page = study.read(base / "sources" / (gold["doc"] + ".json"))
            assert digest(page["text"]) == data[q["id"]]["sha256"]
            target, missing = targets(page, gold)
            keys[q["id"]] = gold["doc"], target, ("aligned" if target else missing)
        for scope in ("given", "library"):
            inp = OUT / panel / (scope + ".json.gz")
            trials = json.loads(gzip.decompress(inp.read_bytes()))
            inputs[f"{panel}/{scope}"] = study.filehash(inp)
            costs[f"{panel}/{scope}"] = trials["stats"]
            for entry in trials["rows"]:
                qid = entry["id"]
                doc, targets_q, status = keys[qid]
                di = entry["docs"].index(doc)
                for arm, packet in entry["packets"].items():
                    body, joined, entire = measures(targets_q, packet["blocks"], di)
                    ledger.append(
                        dict(
                            id=qid,
                            panel=panel,
                            scope=scope,
                            cap=entry["cap"],
                            family=data[qid]["family"],
                            cohort=data[qid]["cohort"],
                            arm=arm,
                            active=entry["active"],
                            status=status,
                            available=any(label for _, label, _ in targets_q),
                            changed=packet["blocks"] != entry["packets"]["flat190"]["blocks"],
                            body=body,
                            joined=joined,
                            same=entire,
                            tokens=packet["tokens"],
                            ms=entry["queryMS"] + packet["ms"],
                        )
                    )

    def aggregate(rows):
        result = {}
        for arm in ARMS:
            selected = [r for r in rows if r["arm"] == arm]
            valid = [r for r in selected if r["status"] == "aligned"]
            result[arm] = dict(
                n=len(selected),
                aligned=len(valid),
                labelPresent=sum(r["available"] for r in valid),
                supportSpan=sum(r["body"] for r in valid),
                spanAndLabel=sum(r["joined"] for r in valid),
                sameBlock=sum(r["same"] for r in valid),
                active=sum(r["active"] for r in selected),
                changed=sum(r["changed"] for r in selected),
                medianMS=round(median(r["ms"] for r in selected), 2),
                meanTokens=round(mean(r["tokens"] for r in selected), 1),
                missing=dict(Counter(r["status"] for r in selected if r["status"] != "aligned")),
            )
        return result

    report = {}
    for scope in ("given", "library"):
        for cap in (160, 900, 5000):
            for cohort in ("natural", "attribution"):
                rows = [r for r in ledger if r["scope"] == scope and r["cap"] == cap and r["cohort"] == cohort]
                groups = {
                    "all": rows,
                    **{p: [r for r in rows if r["panel"] == p] for p in "AB"},
                    **{f: [r for r in rows if r["family"] == f] for f in sorted({r["family"] for r in rows})},
                }
                report[f"{scope}/{cap}/{cohort}"] = {k: aggregate(v) for k, v in groups.items()}
    primary = report["library/900/natural"]

    def diff(counts):
        return counts["speaker"]["sameBlock"] - max(counts[k]["sameBlock"] for k in ORDINARY)

    result = primary["all"]
    gate = (
        diff(result) >= 0.05 * result["speaker"]["aligned"]
        and all(diff(primary[p]) > 0 for p in "AB")
        and sum(diff(primary[f]) > 0 for f in ("email", "chat", "fiction", "court", "interview")) >= 3
        and all(result["speaker"]["sameBlock"] > result[a]["sameBlock"] for a in ("displaced", "roleBlind"))
    )
    study.write_once(
        OUT / "results.json",
        dict(results=report, gate=gate, inputs=inputs, lock=study.filehash(OUT / "reader-lock.json")),
    )
    path = OUT / "scores.json.gz"
    raw = gzip.compress(json.dumps(ledger, separators=(",", ":")).encode(), mtime=0)
    if path.exists():
        assert path.read_bytes() == raw
    else:
        path.write_bytes(raw)
    print(
        "Primary",
        {a: v["sameBlock"] for a, v in result.items()},
        "eligible",
        result["speaker"]["aligned"],
        "gate",
        gate,
    )


if __name__ == "__main__":
    run()
