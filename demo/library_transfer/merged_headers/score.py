"""Evaluate locked original-coordinate predictions against independent cell roles and table boundaries."""

import collections
import gzip
import io
import json
import zipfile

import numpy as np
from openpyxl.utils.cell import range_boundaries

from demo.library_transfer.workspace_build.intake import digest, wire

from .predict import TEMP
from .selection import ARCHIVE, OUT


def load_strings(archive, key):
    return [v.decode("utf-8") if isinstance(v, bytes) else str(v) for v in archive[key].reshape(-1)]


def check_mapping(orig, compressed, rm, cm):
    projected = []
    for name in orig:
        a, b, c, d = range_boundaries(name)
        if a not in cm or c not in cm or b not in rm or d not in rm:
            return False
        projected.append((cm[a] + 1, rm[b] + 1, cm[c] + 1, rm[d] + 1))
    return sorted(projected) == sorted(range_boundaries(n) for n in compressed)


def inside(t, r, c):
    return t[1] <= r <= t[3] and t[0] <= c <= t[2]


def metrics_pair(acc, arm, issued, correct):
    if issued:
        acc[arm + "Issued"] += 1
        acc[arm + ("Valid" if correct else "Wrong")] += 1
    else:
        acc[arm + "Abstained"] += 1


def score_sheet(raw, labels, row):
    counts = collections.Counter()
    examples = []
    if raw["errors"]:
        return dict(id=row["uuid"], source=row["source"], usable=False, reason="native extraction", counts=dict(counts))
    rm = {int(k): v for k, v in raw["rows"].items()}
    cm = {int(k): v for k, v in raw["columns"].items()}
    roles = labels["labels"]
    top, left = map(int, labels["anchor_labels"])
    orig = load_strings(labels, "ranges_original")
    target = load_strings(labels, "ranges")
    if not check_mapping(orig, target, rm, cm):
        return dict(
            id=row["uuid"],
            source=row["source"],
            usable=False,
            reason="published range mapping mismatch",
            originalCells=raw["originalCells"],
            counts={"opportunitiesUnaligned": len(raw["opportunities"])},
        )

    def role(r, c):
        rr = rm.get(r, -10) - top
        cc = cm.get(c, -10) - left
        return int(roles[rr, cc]) if 0 <= rr < roles.shape[0] and 0 <= cc < roles.shape[1] else None

    tables = [range_boundaries(n) for n in orig]
    distinct = collections.defaultdict(set)
    active_meta = []
    for header, col, stop, r, c, base, activated in raw["opportunities"]:
        counts["pairs"] += 1
        h = role(header, col)
        k = role(r, c)
        counts[f"destRole{k}"] += 1
        if h is None or k is None:
            counts["outsideRoleGrid"] += 1
            continue
        if k != 2:
            if activated:
                counts["offDataActivations"] += 1
            continue
        possible = any(inside(t, header, col) and inside(t, r, c) for t in tables)
        good = h == 1 and possible
        counts["data"] += 1
        counts["validParents"] += good
        counts[f"parentRole{h}"] += 1
        has_base = base is not None
        basegood = has_base and role(base, c) == 1 and any(inside(t, base, c) and inside(t, r, c) for t in tables)
        metrics_pair(counts, "physical", True, good)
        metrics_pair(counts, "certified", activated, good)
        metrics_pair(counts, "currentAlternate", has_base, basegood)
        if good:
            counts["trueCoveredCurrentExact"] += 0
            counts["trueCoveredCertifiedExact"] += activated
            counts["validWithoutCurrentMeaningfulHeader"] += not basegood
            counts["certifiedValidWithoutCurrentMeaningfulHeader"] += bool(activated and not basegood)
        distinct["dataCells"].add((r, c))
        distinct["parentGroups"].add((header, col))
        if good:
            distinct["meaningfulGroups"].add((header, col))
        if activated:
            distinct["activeGroups"].add((header, col))
            distinct["activeDataCells"].add((r, c))
            distinct["validActiveGroups" if good else "badActiveGroups"].add((header, col))
            active_meta.append([header, col, stop, r, c, good, h])
            if len(examples) < 6:
                examples.append([header, col, stop, r, c, good, h])
    return dict(
        id=row["uuid"],
        source=row["source"],
        usable=True,
        counts=dict(counts),
        groups={k: len(v) for k, v in distinct.items()},
        examples=examples,
        originalCells=raw["originalCells"],
        mergedRanges=raw["mergedRanges"],
        validTableBoundaries=len(tables),
        activated=active_meta,
    )


def main():
    selection = json.loads((OUT / "selection.json").read_bytes())
    result = {}
    with zipfile.ZipFile(ARCHIVE) as z:
        prefix = z.namelist()[0] + "dataset/"
        for panel, rows in selection["panels"].items():
            lock = json.loads((OUT / ("prediction-" + panel + ".json")).read_bytes())
            hs = {v["id"]: v["fileSHA"] for v in lock["receipts"]}
            results = []
            for row in rows:
                blob = (TEMP / ("prediction-" + row["uuid"] + ".json.gz")).read_bytes()
                assert digest(blob) == hs[row["uuid"]]
                # Object arrays are deliberately disallowed. Source labels are only numeric or fixed strings.
                with np.load(io.BytesIO(z.read(prefix + row["labels_path"])), allow_pickle=False) as labels:
                    results.append(score_sheet(json.loads(gzip.decompress(blob)), labels, row))
            result[panel] = results
    summary = {}
    for k, rows in [*result.items(), ("All", result["A"] + result["B"])]:
        counts = collections.Counter()
        groups = collections.Counter()
        reasons = collections.Counter()
        for rec in rows:
            counts.update(rec["counts"])
            groups.update(rec.get("groups", {}))
            if not rec["usable"]:
                reasons[rec["reason"]] += 1
        summary[k] = dict(
            files=len(rows),
            aligned=sum(x["usable"] for x in rows),
            reasons=dict(reasons),
            activatedSheets=sum(bool(x["counts"].get("certifiedIssued")) for x in rows),
            opportunitySheets=sum(bool(x["counts"].get("data")) for x in rows),
            counts=dict(counts),
            groups=dict(groups),
        )
    (OUT / "results.json").write_bytes(wire(dict(summary=summary, panels=result)))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
