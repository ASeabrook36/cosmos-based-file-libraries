"""Check each sealed opening against the original cells, links and the publisher's automatic answer traces."""

import gzip
import json
from collections import defaultdict
from statistics import mean

from demo.library_transfer.analysis import paired
from demo.library_transfer.natural_questions.outcomes import covers, merge
from demo.library_transfer.reader.engine import tokens

from . import prepare
from .reader import Library, Span, one_line


def contains(answer, text):
    return bool(answer) and " " + answer + " " in " " + prepare.norm(text) + " "


def assess(lib, table, answer, nodes, view):
    visible = defaultdict(list)
    cards = []
    for doc, a, b in view["ranges"]:
        src = lib.sources[doc].text
        assert 0 <= a < b <= len(src)
        cards.append(lib.card(Span(doc, a, b)))
        visible[doc].append((a, b))
    packet = "\n\n".join(cards)
    assert tokens(packet) == view["tokens"] and prepare.sha(packet) == view["sha256"]
    merged = {d: merge(v, lib.sources[d].text) for d, v in visible.items()}
    d = table["doc"]
    original = lib.sources[d].text
    have_header = covers(table["header"], merged.get(d, []))
    valid, endpoints, joined = [], [], []
    for _entry, (ri, ci), target, kind in nodes:
        if not 0 <= ri < len(table["rows"]) or table["rows"][ri] is None:
            continue
        a, b = table["rows"][ri]
        # Some original cell strings themselves contain the separator. Never infer the cell from flattened offsets.
        if not 0 <= ci < len(table["nativeRows"][ri]):
            continue
        native_cell, native_links = table["nativeRows"][ri][ci]
        full_row = covers([a, b], merged.get(d, []))
        if kind == "table":
            if not contains(answer, native_cell):
                continue
            pos = a + sum(len(s) + 3 for s, _ in table["nativeRows"][ri][:ci])
            assert original[pos : pos + len(native_cell)] == native_cell
            endpoint = any(
                contains(answer, original[max(pos, x) : min(pos + len(native_cell), y)])
                for x, y in merged.get(d, [])
                if max(pos, x) < min(pos + len(native_cell), y)
            )
        elif kind == "passage":
            aid = table["links"].get(target)
            if not aid or target not in native_links or not contains(answer, lib.sources[aid].text):
                continue
            endpoint = aid in merged and (
                contains(answer, lib.titles[aid])
                or any(contains(answer, lib.sources[aid].text[x:y]) for x, y in merged[aid])
            )
        else:
            raise ValueError(kind)
        valid.append(kind)
        endpoints.append(endpoint)
        joined.append(endpoint and have_header and full_row)
    return dict(
        tokens=view["tokens"],
        visibleAnswer=contains(answer, packet),
        validNodes=len(valid),
        endpoint=any(endpoints) if valid else None,
        joined=any(joined) if valid else None,
        kinds=sorted(set(valid)),
    )


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def run():
    root = prepare.OUT
    selected = prepare.study.read(root / "selection.json")["groups"]
    for panel, records in selected.items():
        assert all((root / panel / (prepare.sha(r["id"])[:20] + ".json.gz")).is_file() for r in records)
    gold = {r["question_id"]: r for r in prepare.study.read(prepare.DATA / "hybridqa-dev.json")}
    rows = []
    for panel, records in selected.items():
        assets = load(root / panel / "sources.json.gz")
        lib = Library(records)
        assert {k: v.text for k, v in lib.sources.items()} == assets["texts"]
        assert lib.titles == assets["titles"] and lib.tables == assets["tables"]
        for rec in records:
            qid = rec["id"]
            key = gold[qid]
            assert (key["question"], key["table_id"]) == (rec["question"], rec["table"])
            answer = prepare.norm(key["answer-text"])
            table = dict(assets["tables"][rec["table"]])
            original = prepare.study.read(prepare.CACHE / (rec["tableBlob"] + ".json"))
            table["nativeRows"] = [[(one_line(c[0]), c[1]) for c in row] for row in original["data"]]
            opened = load(root / panel / (prepare.sha(qid)[:20] + ".json.gz"))
            assert opened["id"] == qid
            views = {
                scope + "/" + name: assess(lib, table, answer, key["answer-node"], view)
                for scope, arms in opened["ranges"].items()
                for name, view in arms.items()
            }
            rows.append(
                dict(id=qid, table=rec["table"], panel=panel, publishedNodes=len(key["answer-node"]), views=views)
            )
    report = {}
    for scope in ("supplied", "library"):
        for cap in (900, 1900):
            panels = {}
            for panel in ("A", "B", "all"):
                sample = [r for r in rows if panel == "all" or r["panel"] == panel]
                docs = {r["id"]: r["table"] for r in sample}
                data = {}
                stats = {}
                for method in ("flat", "nearby", "independent", "relocated", "linked"):
                    views = [(r["id"], r["views"][f"{scope}/{method}/{cap}"]) for r in sample]
                    for q, v in views:
                        if v["joined"] is not None:
                            data.setdefault(("source", q), {})[method] = dict(
                                supported=v["joined"], genre="linked tables"
                            )
                    stats[method] = dict(
                        n=len(views),
                        traceable=sum(v["joined"] is not None for _, v in views),
                        joined=sum(bool(v["joined"]) for _, v in views),
                        endpoint=sum(bool(v["endpoint"]) for _, v in views),
                        visibleAnswer=sum(v["visibleAnswer"] for _, v in views),
                        meanSourceTokens=round(mean(v["tokens"] for _, v in views), 1),
                    )
                comparisons = {m: paired(data, m, "linked", docs) for m in stats if m != "linked"}
                panels[panel] = dict(
                    methods=stats,
                    linkedVs=comparisons,
                    passesSourceGate=all(v["gainPP"] >= 5 for v in comparisons.values()),
                )
            report[f"{scope}/{cap}"] = panels
    advanced = [
        k for k, panels in report.items() if k.endswith("/900") and all(panels[p]["passesSourceGate"] for p in "AB")
    ]
    prepare.study.write_once(
        root / "outcomes.json",
        dict(
            source=prepare.study.filehash(root / "selection.json"),
            promoted=advanced,
            measure="Traceable endpoint plus the original complete source row and headers. Published endpoints "
            "are automatically located, may be ambiguous and do not establish a fully supported answer.",
            results=report,
            rows=rows,
        ),
    )
    print(
        "promotion", advanced, {k: {a: s["joined"] for a, s in v["all"]["methods"].items()} for k, v in report.items()}
    )


if __name__ == "__main__":
    run()
