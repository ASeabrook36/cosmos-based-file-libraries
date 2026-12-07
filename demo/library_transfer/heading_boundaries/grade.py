"""Audit literal evidence and source-local heading coverage on real publisher keys."""

from bisect import bisect_right
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.claim_evidence import score_packets, scoring, search
from demo.library_transfer.claim_heading_transfer.grade import scope_facts
from demo.library_transfer.claim_transfer import material
from demo.library_transfer.claim_transfer.grade import public_keys
from demo.library_transfer.claim_transfer.trial import sha
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships.evidence import assess
from demo.library_transfer.reader.engine import tokens

from .trial import CLAIMS, OUT, PANELS, fixture


def local_spans(index, blocks):
    """Only retain original intervals whose native ancestry appears inside the same citation by the body."""
    valid = defaultdict(list)
    for block in blocks:
        seen = []
        for d, a, b in block:
            lo = a
            seen.append((a, b))
            starts, paths = index.sections[d]
            while lo < b:
                idx = bisect_right(starts, lo) - 1
                hi = min(starts[idx + 1], b) if idx + 1 < len(starts) else b
                path = paths[idx] if idx >= 0 else []
                if all(any(x <= s.start and s.end <= y for x, y in seen) for s in path):
                    valid[d].append((lo, hi))
                lo = hi
    return valid


def claim_local_elements(index, spans):
    result = set()
    for d, parts in spans.items():
        merged = []
        for a, b in sorted(parts):
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        start_positions, els = index.lookup[d]
        for a, b in merged:
            at = max(0, bisect_right(start_positions, a) - 1)
            while at < len(els) and els[at][0] < b:
                lo, hi, k = els[at]
                if lo >= a and hi <= b:
                    result.add(search.element_id(index.pages[d], k))
                at += 1
    return result


def process(panel):
    index, scopes = fixture(panel)
    claim = panel.startswith("Claim")
    if claim:
        base = CLAIMS / panel[-1]
        available = set(search.load(base / "search/available.json.gz"))
        projections = score_packets.build_receipt_index(base, available)
        keys = {r["id"]: score_packets.normalized_claim(r)[0] for r in study.read(base / "eval/claims.json")}
    else:
        texts = {p["document"]: p["text"] for p in index.pages}
        keys0 = public_keys(texts) if panel == "Public40" else study.read(material.MIXED / panel[-1] / "eval/gold.json")
        keys = {r["id"]: r for r in keys0}
        structs = {
            p["document"]: (starts, [[[r.start, r.end] for r in path] for path in paths])
            for p, (starts, paths) in zip(index.pages, index.sections, strict=True)
        }
    rows = []
    for mode in scopes:
        root = OUT / panel / mode
        seal = study.read(root / "complete.json")
        assert seal["freeze"] == study.filehash(OUT / panel / "freeze.json")
        for file, h in seal["archives"].items():
            assert study.filehash(root / file) == h
            r = search.load(root / file)
            key = keys[r["id"]]
            if not claim:
                expanded, _ = scope_facts(key, structs, texts)
            arms = {}
            memo = {}
            for k, v in r["cases"].items():
                base, cap, var = k.split("/")
                cap = int(cap)
                if claim:
                    vv = score_packets.verify_packet(projections, v, cap)
                else:
                    render = []
                    for no, block in enumerate(v["blocks"], 1):
                        doc = block[0][0]
                        p = index.pages[doc]
                        assert r["grant"] is None or p["document"] in r["grant"]
                        assert all(d == doc and 0 <= a < b <= len(p["text"]) for d, a, b in block)
                        render.append(f"[S{no}] {p['title']}\n" + "\n".join(p["text"][a:b] for _, a, b in block))
                    msg = "\n\n".join(render)
                    assert sha(msg) == v["sha256"] and tokens(msg) == v["sourceTokens"] <= cap
                if v["sha256"] not in memo:
                    local = local_spans(index, v["blocks"])
                    if claim:
                        dims = scoring.assess(key, vv["visible"], available, partial=vv["partial"])
                        vis = claim_local_elements(index, local)
                        # The displayed title identifies the original page in every rendered citation.
                        vis.update(search.element_id(index.pages[blk[0][0]], "title") for blk in v["blocks"])
                        assert vis <= vv["visible"]
                        vals = (
                            dims["contentComplete"],
                            dims["withContextComplete"],
                            scoring.assess(key, vis, available)["contentComplete"],
                        )
                    else:
                        ranges = [[index.pages[d]["document"], a, b] for blk in v["blocks"] for d, a, b in blk]
                        view = dict(ranges=ranges, tokens=v["sourceTokens"])
                        lv = dict(
                            view,
                            ranges=[[index.pages[d]["document"], a, b] for d, spans in local.items() for a, b in spans],
                        )
                        vals = tuple(
                            x["fullProof"]
                            for x in (assess(texts, key, view), assess(texts, expanded, view), assess(texts, key, lv))
                        )
                    memo[v["sha256"]] = vals
                full, strict, localized = memo[v["sha256"]]
                assert full is True or localized is not True
                arms[k] = dict(
                    full=full,
                    strict=strict,
                    local=localized,
                    hash=v["sha256"],
                    ms=v["packMs"],
                    tokens=v["sourceTokens"],
                    ownsBody=v["preserved"],
                    fellBack=v["fallback"],
                    cross=v["crossingBlocks"],
                )
            rows.append(dict(id=key["id"], panel=panel, scope=mode, cohort=key["cohort"], arms=arms))
    search.store(OUT / panel / "grades.json.gz", rows)
    return rows


def aggregates(qs):
    result = {}
    for key in qs[0]["arms"]:
        b, c, m = key.split("/")
        pre = f"{b}/{c}/"
        vs = [q["arms"][key] for q in qs]
        baselines = {}
        for name in ("original", "path", "nearest", "preceding"):
            ref = [q["arms"][pre + name] for q in qs]
            pair = list(zip(vs, ref, strict=True))
            baselines[name] = {
                ep: dict(
                    win=sum(a[ep] is True and orig[ep] is False for a, orig in pair),
                    loss=sum(a[ep] is False and orig[ep] is True for a, orig in pair),
                )
                for ep in ("full", "strict", "local")
            }
        result[key] = dict(
            n=len(qs),
            mapped=sum(v["full"] is not None for v in vs),
            facts=sum(v["full"] is True for v in vs),
            strict=sum(v["strict"] is True for v in vs),
            local=sum(v["local"] is True for v in vs),
            holdsOriginal=sum(v["ownsBody"] for v in vs),
            fallback=sum(v["fellBack"] for v in vs),
            originalCrossings=sum(v["cross"] > 0 for v in vs),
            compared=baselines,
            changed=sum(q["arms"][pre + "original"]["hash"] != q["arms"][key]["hash"] for q in qs),
            medianPackagingMs=median(v["ms"] for v in vs),
            meanTokens=mean(v["tokens"] for v in vs),
        )
    return result


def run():
    rows = [r for p in PANELS for r in process(p)]
    groups = defaultdict(list)
    for q in rows:
        k = (
            q["scope"]
            + "/"
            + ("claims" if q["panel"].startswith("Claim") else "named" if q["panel"] == "Public40" else "mixed")
        )
        for name in {k, k + "/" + q["cohort"], k + "/" + q["panel"], k + "/" + q["panel"] + "/" + q["cohort"]}:
            groups[name].append(q)
    out = {k: aggregates(v) for k, v in sorted(groups.items())}
    study.write_once(
        OUT / "summary.json",
        dict(verified={p: study.filehash(OUT / p / "grades.json.gz") for p in PANELS}, summary=out),
    )
    for name, s in out.items():
        if name not in (
            "library/claims/natural",
            "library/claims/enriched",
            "library/mixed",
            "supplied/mixed",
            "library/named",
            "supplied/named",
        ):
            continue
        for cap in ("160", "900"):
            print(
                name,
                cap,
                {
                    k.split("/")[-1]: (v["facts"], v["strict"], v["local"])
                    for k, v in s.items()
                    if k.startswith("flat190/" + cap + "/")
                },
                flush=True,
            )


if __name__ == "__main__":
    run()
