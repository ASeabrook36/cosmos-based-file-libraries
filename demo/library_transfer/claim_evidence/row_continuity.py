"""Audit connections between marked original cells using existing rendered source receipts."""

import argparse
from collections import defaultdict

from demo.library_transfer.claim_evidence import page, score_packets as original, scoring
from demo.library_transfer.eval import study

OUT = study.root_for("claim-evidence-row-continuity")
NATIVE = study.root_for("claim-evidence-blind-diagnosis")
MEASURES = ("content", "context", "sameBlock", "contiguous", "fullRow", "contextAndContiguous")


def source_rows(base, projections):
    """Group by original nested lists. Original cells that span rows retain their authored starting row."""
    cells, extent = {}, {}
    for d, f in enumerate(study.read(base / "library.json")):
        p = original.read_gz(base / "sources" / (f["sha256"] + ".json.gz"))
        canonical = page.build(p)
        title, text = canonical["title"], canonical["text"]
        assert (title, text) == projections[d][:2]
        for table in (k for k in p["order"] if k.startswith("table_")):
            for y, row in enumerate(p[table]["table"]):
                address = (d, table, y)
                line = []
                for cell in row:
                    pos = canonical["elements"][cell["id"]]
                    if pos["end"] <= pos["start"]:
                        continue
                    uid = original.nfc(title + "_" + cell["id"])
                    interval = (pos["start"], pos["end"])
                    assert uid not in cells
                    cells[uid] = (address, interval)
                    line.append(interval)
                if line:
                    assert all(text[a[1]:b[0]].strip("\t") == "" for a, b in zip(line, line[1:]))
                    extent[address] = (line[0][0], line[-1][1])
    return cells, extent


def required(claim, cells):
    entries = []
    for index, content, contexts in scoring.targets(claim):
        rows = defaultdict(list)
        for cid in sorted(content & cells.keys()):
            address, interval = cells[cid]
            rows[address].append((cid, interval))
        qualified = {a: sorted(items, key=lambda r: r[1]) for a, items in rows.items() if len(items) >= 2}
        entries.append((index, content, set.union(*contexts.values()), qualified))
    return entries


def inside(interval, ranges):
    lo, hi = interval
    return any(a <= lo <= hi <= b for a, b in ranges)


def continuity(packet, entries, extent):
    visible = set(packet["visible"])
    by_doc = defaultdict(list)
    for index, block in enumerate(packet["blocks"], 1):
        by_doc[block[0][0]].append((index, [(a, b) for _, a, b in block]))
    results = []
    for index, elements, contexts, groups in entries:
        traces = []
        for addr, fields in groups.items():
            blocks = by_doc[addr[0]]
            span = (fields[0][1][0], fields[-1][1][1])
            traces.append(dict(
                row=addr, cells=[str(x[0]) for x in fields],
                sameBlock=[i for i, spans in blocks if all(inside(cell[1], spans) for cell in fields)],
                contiguous=[i for i, spans in blocks if inside(span, spans)],
                fullRow=[i for i, spans in blocks if inside(extent[addr], spans)],
            ))
        content = elements <= visible
        context = content and contexts <= visible
        counts = {name: content and all(t[name] for t in traces) for name in ("sameBlock", "contiguous", "fullRow")}
        assert int(counts["fullRow"]) <= counts["contiguous"] <= counts["sameBlock"] <= content
        results.append(dict(
            index=index, eligible=bool(groups), content=content, context=context, **counts,
            contextAndContiguous=context and counts["contiguous"], rows=traces,
        ))
    applicable = [r for r in results if r["eligible"]]
    return dict(
        allAlternatives=bool(applicable) and len(applicable) == len(results),
        someAlternatives=bool(applicable),
        **{m: any(r[m] for r in applicable) for m in MEASURES},
        anyAlternativeContent=any(r["content"] for r in results),
        anyAlternativeContext=any(r["context"] for r in results),
        alternatives=results,
    )


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        det = r["arms"]["flat190"]
        for panel in (r["panel"], "combined"):
            key = f'{r["cap"]}/{panel}/{r["cohort"]}'
            groups[key + "/all"].append(r)
            if det["allAlternatives"]:
                groups[key + "/allEligible"].append(r)
            elif det["someAlternatives"]:
                groups[key + "/mixedEligibility"].append(r)
    out = {}
    for key, subset in groups.items():
        out[key] = dict(
            n=len(subset),
            arms={a: {m: sum(r["arms"][a][m] for r in subset) for m in (*MEASURES, "anyAlternativeContent",
                                                                        "anyAlternativeContext")}
                  for a in sorted(original.ARMS)},
        )
    return out


def native_crosscheck(rows):
    examples = study.read(NATIVE / "paired.json")["cases"]
    by_id = {r["id"]: r for r in rows if r["cap"] == 900 and r["cohort"] == "natural"}
    summary = defaultdict(lambda: defaultdict(int))
    cases = []
    for z in examples:
        original_row = by_id[z["id"]]
        records = {}
        for arm in ("flat190", "governing"):
            s = original_row["arms"][arm]
            g = z["arms"][arm]
            bucket = ("noQualifyingRow" if not s["someAlternatives"] else
                      "incompleteContent" if not s["content"] else
                      "contiguous" if s["contiguous"] else "markedCellsSeparated")
            records[arm] = dict(bucket=bucket, eligible=s["allAlternatives"], anyEligible=s["someAlternatives"],
                                sameBlock=s["sameBlock"], contiguous=s["contiguous"], fullRow=s["fullRow"],
                                support=g["fullySupported"], correct=g["correct"], verdict=g["answer"]["verdict"])
            for name in (bucket, f"{arm}/{bucket}"):
                for field, val in (("answers", 1), ("correct", g["correct"]), ("fullySupported", g["fullySupported"])):
                    summary[name][field] += int(val)
        cases.append(dict(id=z["id"], tier=z["tier"], arms=records))
    return dict(cases=cases, groups=summary)


def run():
    OUT.mkdir(exist_ok=True)
    rows, hashes = [], {}
    for p in "AB":
        base = original.ROOT / p
        complete_path, key_path = base / "search/complete.json", base / "eval/claims.json"
        completed = study.read(complete_path)
        available = set(original.read_gz(base / "search/available.json.gz"))
        projections = original.build_receipt_index(base, available)
        cells, extent = source_rows(base, projections)
        hashes[p] = {"complete": study.filehash(complete_path), "claims": study.filehash(key_path)}
        for raw in study.read(key_path):
            claim, _ = original.normalized_claim(raw)
            uid = claim["id"]
            path = base / "search" / (uid + ".json.gz")
            assert study.filehash(path) == completed["questions"][uid]
            receipt = original.read_gz(path)
            entries = required(claim, cells)
            for cap, packets in receipt["cases"].items():
                assert packets.keys() == original.ARMS
                arms = {}
                for a, packet in sorted(packets.items()):
                    verified = original.verify_packet(projections, packet, int(cap))
                    arms[a] = continuity(packet, entries, extent)
                    expected = scoring.assess(claim, verified["visible"], available)
                    assert arms[a]["anyAlternativeContent"] == expected["contentComplete"]
                    assert arms[a]["anyAlternativeContext"] == expected["withContextComplete"]
                rows.append(dict(id=uid, panel=p, cohort=claim["cohort"], cap=int(cap), arms=arms))
        print("verified", p, flush=True)
    original.write_gz(OUT / "rows.json.gz", rows)
    native = native_crosscheck(rows)
    study.write_once(OUT / "results.json", dict(
        inputHashes=hashes, protocolSHA256=study.filehash(original.PACKAGE / "row_continuity.md"),
        codeSHA256=study.filehash(original.PACKAGE / "row_continuity.py"),
        fullAuditSHA256=study.filehash(OUT / "rows.json.gz"), answersSHA256=study.filehash(NATIVE / "paired.json"),
        packets=len(rows)*len(original.ARMS), summary=summarize(rows), conditionalVerdicts=native,
    ))
    for k, v in summarize(rows).items():
        if "combined/natural" in k:
            print(k, v["n"], v["arms"]["flat190"], v["arms"]["governing"], flush=True)
    print("native", dict(native["groups"]), flush=True)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    run()
