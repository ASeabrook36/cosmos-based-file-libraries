"""Score frozen original-character exposure and verify every rendered evidence handle."""

from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.reader.engine import tokens

from . import prepare, search


def inspect_view(docs, ref, view):
    ranges = view["ranges"]
    for d, a, b in ranges:
        assert d in docs and 0 <= a < b <= len(docs[d]["text"])
    text = "\n\n".join(f"[S{i}] {docs[d]['title']}\n" + docs[d]["text"][a:b] for i, (d, a, b) in enumerate(ranges, 1))
    assert tokens(text) == view["tokens"] and study.qc.digest(text.encode()) == view["sha"]
    groups = defaultdict(list)
    for src in ref["spans"]:
        if src["start"] is not None:
            assert docs[ref["document"]]["text"][src["start"] : src["end"]] == src["text"]
        groups[src["text"].strip().casefold()].append(src)
    visible = {}
    possible = {}
    for name, points in groups.items():
        valid = [o for o in points if o["start"] is not None]
        visible[name] = any(search.contains(ranges, ref["document"], o["start"], o["end"]) for o in valid)
        possible[name] = bool(valid)
    aggregate = all if ref["family"] == "quoref" else any
    return dict(
        supported=bool(groups and aggregate(visible.values())),
        locatable=bool(groups and aggregate(possible.values())),
        document=any(d == ref["document"] for d, _, _ in ranges),
        genre=ref["family"],
        tokens=view["tokens"],
    )


def run():
    roots = {panel: prepare.OUT / panel for panel in "AB"}
    assert all((p / "complete.json").is_file() for p in roots.values())
    comparisons = defaultdict(dict)
    active = Counter()
    sources = {}
    costs = {}
    case_rows = []
    source_locks = {}
    for panel, base in roots.items():
        docs = study.read(base / "documents.json")
        key = {r["id"]: r for r in study.read(base / "labels.json")}
        seal = study.read(base / "selection.json")
        assert study.filehash(base / "labels.json") == seal["inputs"]["labels.json"]
        complete = study.read(base / "complete.json")
        assert study.filehash(base / "packets.json.gz") == complete["packets"]
        source_locks[panel] = {
            name: study.filehash(base / name) for name in ("selection.json", "search-lock.json", "complete.json")
        }
        for q in load(base / "packets.json.gz"):
            uid = q["id"]
            assert uid not in sources
            fam = key[uid]["family"]
            sources[uid] = key[uid]["document"]
            for condition, case in q["cases"].items():
                scope, cap = condition.split("/")
                edge = case["edge"]
                values = {k: inspect_view(docs, key[uid], v) for k, v in case["views"].items()}
                assert all(v["tokens"] <= int(cap) for v in values.values())
                if edge is None:
                    assert all(case["views"][k] == case["views"]["flat"] for k in ("previous", "moved", "resolved"))
                else:
                    d = edge["doc"]
                    assert search.contains(case["views"]["resolved"]["ranges"], d, *edge["mention"])
                    assert search.contains(case["views"]["resolved"]["ranges"], d, *edge["name"])
                    assert not search.contains(case["views"]["flat"]["ranges"], d, *edge["name"])
                groups = ("all", panel, fam, f"{panel}-{fam}", "activated" if edge else "fallback")
                for g in groups:
                    name = f"{scope}/{cap}/{g}"
                    comparisons[name]["retrieval", uid] = values
                    active[name] += int(bool(edge))
                case_rows.append(
                    dict(
                        id=uid,
                        panel=panel,
                        family=fam,
                        condition=condition,
                        source=key[uid]["document"],
                        activated=edge is not None,
                        values=values,
                    )
                )
        t = complete["timings"]
        ing = study.read(base / "ingestion.json")
        costs[panel] = dict(
            ingestion=ing,
            documents=len(docs),
            sourceCharacters=sum(len(d["text"]) for d in docs.values()),
            ordinaryTwoGranularityIndexBuildMs=complete["indexBuildMs"],
            storedInferredFilesBytes=sum(f.stat().st_size for f in (base / "inferred").glob("*.json")),
            medianLocalMs={
                f: median(v[f] for v in t) for f in ("queryMs", "rankMs", "flatRenderMs", "conditionalAndControlsMs")
            },
        )
    groups = {}
    for group, rows in comparisons.items():
        methods = {}
        for arm in search.ARMS:
            rs = [r[arm] for r in rows.values()]
            methods[arm] = dict(
                n=len(rs),
                located=sum(r["supported"] for r in rs),
                scorable=sum(r["locatable"] for r in rs),
                documents=sum(r["document"] for r in rs),
                meanTokens=mean(r["tokens"] for r in rs),
            )
        groups[group] = dict(
            activated=active[group],
            methods=methods,
            vs={arm: paired(rows, arm, "resolved", sources) for arm in search.ARMS if arm != "resolved"},
        )
    promoted = {}
    for scope in ("file", "library"):
        beats = []
        for p in "AB":
            m = groups[f"{scope}/160/{p}"]["methods"]
            beats.append(all(m["resolved"]["located"] > m[a]["located"] for a in ("flat", "nearby", "previous")))
        promoted[scope] = all(beats)
    study.write_once(
        prepare.OUT / "results.json",
        dict(
            groups=groups,
            sourceSeals=source_locks,
            costs=costs,
            nativeGate=promoted,
            unit="Original released answer offsets visible within the true file. No inference of full support.",
        ),
    )
    study.write_once(prepare.OUT / "source-cases.json", case_rows)
    for g in ("library/160/all", "file/160/all", "library/500/all", "file/500/all"):
        print(g, groups[g]["activated"], {a: v["located"] for a, v in groups[g]["methods"].items()}, flush=True)
    print("Gate", promoted, flush=True)


if __name__ == "__main__":
    run()
