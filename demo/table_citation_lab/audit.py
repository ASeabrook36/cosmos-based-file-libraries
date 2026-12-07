"""Use held-out originals to audit every offered binding and replay each actual search path under all presentations."""

import gzip
from contextlib import ExitStack

import trial


def traces(tier, base=None):
    folder = trial.OUT if base is None else base
    return trial.json.loads(gzip.decompress((folder / tier / "traces.json.gz").read_bytes()))


def by_line(sources):
    out = {}
    for s in sources:
        for num, line in enumerate(s["text"].splitlines(), s["start_line"]):
            key = (s["document"], num)
            assert key not in out or out[key] == line
            out[key] = line
    return out


def covers(q, sources):
    return [
        all(any(s["document"] == e["document"] and e["quote"] in s["text"] for s in sources) for e in fact["evidence"])
        for fact in q["facts"]
    ]


def run():
    gold = {q["id"]: q for f in (trial.HERE / "fixture").glob("*/gold.json") for q in trial.read(f)}
    checked = {}
    summary = {}
    path_cache = {}
    for tier in trial.MODELS:
        cases = []
        for r in traces(tier):
            family = r["family"]
            qid = r["id"]
            key = family, tuple(x["query"] for x in r["searches"])
            if key not in path_cache:
                with ExitStack() as stack:
                    readers = {a: stack.enter_context(trial.server_for(family, a)) for a in trial.ARMS}
                    paths = []
                    for query in key[1]:
                        packets = {a: trial.public_packet(s, a, query) for a, s in readers.items()}
                        base = packets["current"]
                        lines = by_line(base["sources"])
                        for p in packets.values():
                            assert p["sources"] == base["sources"] and p["metadata"] == base["metadata"]
                        coords = {
                            a: {(doc, int(n)) for doc, ns in p["labels"].items() for n in ns}
                            for a, p in packets.items()
                        }
                        assert coords["long"] == coords["compact"]
                        for doc, n in sorted(coords["long"]):
                            receipt = readers["compact"].citation_aliases.canonical(
                                packets["compact"]["labels"][doc][str(n)]
                            )
                            counterpart = packets["long"]["labels"][doc][str(n)]
                            if receipt not in checked:
                                old_result = readers["long"].call("open_row_citation", {"citation": counterpart})
                                c = readers["compact"].call("open_row_citation", {"citation": receipt})
                                assert old_result["sources"] == c["sources"]
                                source = (trial.HERE / "fixture" / family / "originals" / doc).read_bytes()
                                orig = source.decode().splitlines()
                                row_header = trial.previous.original_header(orig, n)
                                for s, expected in zip(c["sources"], [row_header, n], strict=True):
                                    assert s["document"] == doc and s["start_line"] == expected == s["end_line"]
                                    assert s["source_sha256"] == trial.sha(source) and s["text"].splitlines() == [
                                        orig[expected - 1]
                                    ]
                                checked[receipt] = [doc, row_header, n]
                            _, h, _ = checked[receipt]
                            assert (doc, h) in lines and (doc, n) in lines
                        paths.append({a: p["viewTokens"] for a, p in packets.items()})
                    path_cache[key] = paths
            if r["arm"] == "compact":
                with trial.server_for(family, "compact") as fresh:
                    saved = r["binding"]["saved"]
                    for alias, target in saved["citations"].items():
                        a = fresh.call("open_row_citation", {"citation": alias, "binding": saved})
                        b = fresh.call("open_row_citation", {"citation": target})
                        assert a == b and trial.sources_for(fresh, target) == r["binding"]["locations"][alias]
            evidence = [s for p in r["searches"] for s in p["sources"]]
            first = covers(gold[qid], r["searches"][0]["sources"])
            final = covers(gold[qid], evidence)
            cases.append(
                dict(
                    tier=tier,
                    id=qid,
                    family=family,
                    arm=r["arm"],
                    openingComplete=all(first),
                    finalComplete=all(final),
                    openingFacts=sum(first),
                    finalFacts=sum(final),
                    facts=len(final),
                    nSearches=len(r["searches"]),
                    sameQueriesTokens={a: sum(p[a] for p in path_cache[key]) for a in trial.ARMS},
                )
            )
        summary[tier] = cases
    first_paths = {
        tuple((p.parent.name, q["question"]))
        for p in (trial.HERE / "fixture").glob("*/gold.json")
        for q in trial.read(p)
    }
    initial = {
        a: sum(
            path_cache[f, (q,)][0][a]
            if (f, (q,)) in path_cache
            else next(v[0][a] for (family, queries), v in path_cache.items() if q == queries[0] and f == family)
            for f, q in first_paths
        )
        for a in trial.ARMS
    }
    out = dict(
        uniqueAuditedBindings=len(checked),
        distinctObservedQuerySequences=len(path_cache),
        initialTokens=initial,
        byModel=summary,
    )
    trial.save(trial.OUT / "evidence-audit.json", out)
    print("distinct bindings", len(checked), "opening view tokens", initial)


if __name__ == "__main__":
    run()
