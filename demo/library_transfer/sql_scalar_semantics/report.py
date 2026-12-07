"""Regenerate every held-out scalar/receipt from the original database and verify all reported denominators."""
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median, quantiles
from zipfile import ZipFile

from demo.library_transfer.eval import study
from demo.library_transfer.sql_scalar_holdout import evaluate,fetch
from demo.library_transfer.sql_table_transfer import prepare as prior
from . import adapter,grain,replay,selection


def verify():
    out=selection.OUT
    draw=study.read(out/"selection.json")
    required_members = {s["member"] for s in draw["sources"].values()}
    tennis = next(v for v in study.read(prior.OUT / "selection.json")["selected"] if v["id"] == "dev-486")
    required_members.add(tennis["member"])
    missing = [m for m in required_members if not (prior.CACHE/"spider-sql-transfer"/m).is_file()]
    if missing:
        assert study.filehash(prior.ARCHIVE) == prior.SHA
        with ZipFile(prior.ARCHIVE) as archive:
            for member in missing:
                prior.cache_db(archive, member)
    data=study.read(out/"results.json")
    lock=study.read(out/"execution-lock.json")
    assert lock==dict(source=study.filehash(Path(replay.__file__)),selection=study.filehash(out/"selection.json"))
    assert data["source"]==study.filehash(out/"execution-lock.json") and data["probeSHA"]==study.filehash(out/"probes.json")
    for p,h in draw["seal"].items(): assert study.filehash(study.ROOT/p)==h
    by_source=defaultdict(list)
    for r in data["rows"]: by_source[r["source"]].append(r)
    planned=defaultdict(list)
    for probe in study.read(out/"probes.json")["probes"]: planned[probe["source"]].append(probe)
    checks=defaultdict(list)
    for r in data["probes"]: checks[r["source"]].append(r)
    for name,s in draw["sources"].items():
        with closing(adapter.NativeTable.open(prior.CACHE/"spider-sql-transfer"/s["member"],s["table"],s["revision"])) as src:
            for r in by_source[name]:
                q=draw["questions"][r["id"]]
                cert=src.calculate(q["plan"])
                assert cert==r["proof"]
                actual=replay.validate_card(src,cert,q["sql"])
                assert adapter.tagged(actual)==r["sqlValue"] and replay.legacy(src,q["plan"])==r["legacy"]
                assert r["nativeMatches"] and r["legacyMatches"]==bool(r["legacy"]["complete"] and replay.equal(r["legacy"]["value"],actual))
                if "grain" in r:
                    dec=grain.describe(src,q["question"],q["plan"]["filters"])
                    assert all(r["grain"][k]==v for k,v in dec.items())
            for probe,original in zip(planned[name],checks[name],strict=True):
                cert=src.calculate(probe["plan"])
                assert probe["kind"]==original["kind"] and cert["receiptSHA"]==original["receiptSHA"]
                assert replay.equal(cert["answer"],original["reference"])
    external=evaluate.OUT
    eh=study.read(external/"selection.json");es=study.read(external/"results.json")
    assert es["selection"]==study.filehash(external/"selection.json")
    for name,h in eh["inputs"].items(): assert study.filehash(fetch.CACHE/name)==h
    for q,r in zip(eh["queries"],es["rows"],strict=True):
        with closing(adapter.NativeTable.open(fetch.CACHE/(q["db"]+".sqlite"),q["table"],eh["inputs"][q["db"]+".sqlite"])) as src:
            cert=src.calculate(q["plan"])
            v=replay.validate_card(src,cert,q["sql"])
            assert cert==r["native"] and adapter.tagged(v)==r["sqlValue"] and replay.legacy(src,q["plan"])==r["legacy"]
    natural=[r for r in data["rows"] if r["id"] in draw["scalar"]]
    grain_rows=[r["grain"] for r in data["rows"] if "grain" in r]
    exits=Counter(r["status"] for r in grain_rows)
    summary=dict(originalSQLQueries=len(data["rows"]),newDatabases=len({v["db"] for v in draw["sources"].values()}),
        newTables=len(draw["sources"]),primary=len(natural),primaryLegacy=sum(r["legacyMatches"] for r in natural),
        fullLegacy=sum(r["legacyMatches"] for r in data["rows"]),probes=len(data["probes"]),
        probeLegacy=sum(r["legacyMatches"] for r in data["probes"]),external=len(es["rows"]),
        externalLegacy=sum(r["legacySupported"] for r in es["rows"]),grain=dict(counts=exits,
        rawCorrect=sum(r["rowCorrect"] for r in grain_rows),singleCorrect=sum(r["singleCorrect"] for r in grain_rows),
        singleWrong=sum(r["value"] is not None and not r["singleCorrect"] for r in grain_rows),offeredCovers=sum(r["offeredCovers"] for r in grain_rows)),
        costs={k:dict(median=median(r[k] for r in data["rows"]),p95=quantiles([r[k] for r in data["rows"]],n=20)[-1]) for k in ("ordinarySQLms","receiptMs")},
        files={str(p.relative_to(study.RECORDS)):study.filehash(p) for p in (out/"results.json",out/"probes.json",out/"previous-cases-diagnostic.json",out/"stdio-replay.json",external/"results.json")})
    assert len(draw["questions"])==summary["originalSQLQueries"]==208 and len(natural)==80 and len(grain_rows)==154
    study.write_once(out/"verification.json",summary)
    print(summary)

if __name__=="__main__":verify()
