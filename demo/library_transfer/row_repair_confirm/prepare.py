import gzip
import json
import re
from collections import Counter,defaultdict
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.claim_evidence import page,search,select
from demo.library_transfer.eval import study
from demo.library_transfer.heading_confirm import prepare as original

OUT=study.RECORDS/"row-repair-confirm"
HERE=Path(__file__).parent
CELL=re.compile(r"(?:header_)?cell_(\d+)_(\d+)_(\d+)$")


def order(tag,key):
    return select.digest("feverous-row-repair-independent-20261207/"+tag+"/"+str(key))


def previous():
    f=OUT/"previous.json.gz"
    if f.exists():return search.load(f)
    prev=original.history();titles=set(prev["titles"]);claims=set(prev["claims"])
    files={}
    for p in "AB":
        for folder in ("heading-confirm","verified-table-operations","native-table-operations"):
            src=study.RECORDS/folder/p
            d=src/("library.json" if folder=="heading-confirm" else "documents.json")
            q=src/"questions.json";rows=study.read(d)
            files[str(d.relative_to(study.RECORDS))]=study.filehash(d);files[str(q.relative_to(study.RECORDS))]=study.filehash(q)
            titles.update(original.old.title(v["title"]) for v in rows)
            claims.update(original.old.norm(v.get("question",v.get("claim",""))) for v in study.read(q))
    result=dict(titles=sorted(titles),claims=sorted(claims),previousFeverous=951,previousHeading=523,sourceFiles=files,
                previousHistory=study.filehash(original.OUT/"prior-titles-and-questions.json.gz"))
    search.store(f,result);return result


def in_row(alt):
    cells=defaultdict(set)
    for raw in alt["content"]:
        source,kind,ident=select.parse_ref(raw)
        m=CELL.fullmatch(ident)
        if m:
            cells[source,int(m[1]),int(m[2])].add(ident)
    return {k:sorted(v) for k,v in cells.items() if len(v)>=2}


def choose():
    if (OUT/"selection-lock.json").exists():return
    OUT.mkdir(exist_ok=True)
    past=previous();used=set(past["titles"]);wording=set(past["claims"]);manifest={}
    for p,(split,sha) in select.RELEASES.items():
        src=select.DATA/f"feverous-{split}.jsonl";assert study.filehash(src)==sha
        with src.open() as f:
            rows=[r for line in f if (r:=json.loads(line)).get("claim","").strip()]
        rows.sort(key=lambda r:order("questions/"+p,r["id"]))
        questions=[];rubrics=[];titles=set();reserve={}
        for cohort,count in (("natural",32),("same_row_content",24)):
            ids=[]
            for raw in rows:
                claim=raw["claim"]; norm=original.old.norm(claim)
                if norm in wording or original.UNSUITABLE.search(claim):continue
                alternatives=raw["evidence"]
                if cohort=="same_row_content" and (not alternatives or not all(in_row(a) for a in alternatives)):continue
                names={select.parse_ref(k)[0] for a in alternatives for k in a["content"]}
                keys={original.old.title(k) for k in names}
                if not keys or used&keys or any(original.UNSUITABLE.search(t) for t in names):continue
                uid=order("public/"+p,raw["id"])[:20]
                questions.append(dict(id=uid,claim=claim))
                rubrics.append(dict(id=uid,originalId=raw["id"],label=raw["label"],claim=claim,evidence=raw["evidence"],cohort=cohort))
                ids.append(uid);used.update(keys);wording.add(norm);titles.update(names)
                if len(ids)==count:break
            assert len(ids)==count
            reserve[cohort]=ids[:8]
        base=OUT/p
        for name,v in (("questions.json",questions),("eval/claims.json",rubrics),("selection-titles.json",sorted(titles))):
            study.write_once(base/name,v)
        manifest[p]=dict(release=sha,archive=split,natural=32,sameRowContent=24,evidencePages=len(titles),
               reserved=reserve["natural"]+reserve["same_row_content"],reservedNatural=reserve["natural"],
               reservedSameRow=reserve["same_row_content"],files={s:study.filehash(base/s) for s in
                                                             ("questions.json","eval/claims.json","selection-titles.json")})
    study.write_once(OUT/"selection-lock.json",dict(panels=manifest,protocol=study.filehash(HERE/"protocol.md"),
            code=study.filehash(Path(__file__)),prior=study.filehash(OUT/"previous.json.gz"),previousSourceTitles=len(past["titles"])))
    print("Selected raw target pages", {k:v["evidencePages"] for k,v in manifest.items()},flush=True)


def audit():
    historical=previous();seen=set(historical["titles"]);wording=set(historical["claims"]);hashes=set();summary={}
    for p,(split,release_sha) in select.RELEASES.items():
        base=OUT/p;docs=study.read(base/"library.json");roles=study.read(base/"eval/source-roles.json")
        qs=study.read(base/"questions.json"); refs=study.read(base/"eval/claims.json")
        ids={r["originalId"]:r for r in refs}; release=select.DATA/f"feverous-{split}.jsonl";sources={};available=set()
        assert study.filehash(release)==release_sha and len(ids)==len(qs)==56 and all(set(r)=={"id","claim"} for r in qs)
        found=set()
        for line in release.open():
            raw=json.loads(line);key=raw.get("id")
            if key not in ids:continue
            ref=ids[key];assert all(raw[k]==ref[k] for k in ("claim","evidence","label"))
            phrase=original.old.norm(ref["claim"]);assert phrase not in wording;wording.add(phrase);found.add(key)
        assert found==set(ids)
        edges=defaultdict(set)
        for d in docs:
            canon=original.old.title(d["title"]);assert canon not in seen and d["sha256"] not in hashes
            seen.add(canon);hashes.add(d["sha256"])
            raw=gzip.decompress((base/"sources"/(d["sha256"]+".json.gz")).read_bytes());assert select.digest(raw)==d["sha256"]
            obj=json.loads(raw);name=select.title(obj["title"]);assert name==d["title"]
            proj=page.build(obj);sources[name]=obj
            for uid,e in proj["elements"].items():
                if e["end"]>e["start"]:available.add((name,uid))
            edges[name]={select.title(v.split("#",1)[0]) for u in proj["units"] for v in u["links"] if v.split("#",1)[0]}
        targets=set(roles["target"]);assert len(roles["linked"])==40 and len(roles["unrelated"])==160
        for linked,origins in roles["linked"].items():assert all(linked in edges[n] for n in origins)
        unrelated=set(roles["unrelated"]);assert all(not edges[n]&unrelated for n in targets)
        assert all(not edges[n]&targets for n in unrelated)
        missing=[];counts=Counter();groups=Counter();grids={}
        for r in refs:
            counts[r["cohort"]]+=1
            qualifies=bool(r["evidence"]) and all(in_row(a) for a in r["evidence"]);groups[r["cohort"]+"/rowQualified"]+=qualifies
            if r["cohort"]=="same_row_content":assert qualifies
            for a in r["evidence"]:
                required=set(a["content"])|{v for values in a["context"].values() for v in values}
                absent=[v for v in required if (lambda n,k,i:(n,i))( *select.parse_ref(v)) not in available]
                if absent:missing.append(dict(id=r["id"],missing=sorted(absent)))
                for (article,t,y),ids_in_row in in_row(a).items():
                    if (article,t) not in grids:grids[article,t]=page.grid(sources[article][f"table_{t}"]["table"])[0]
                    physical={c.ident for c in grids[article,t][y].values()}
                    assert set(ids_in_row)<=physical
                    groups[r["cohort"]+"/verifiedMarkedCellGroups"]+=1
                groups[r["cohort"]+"/alternatives"]+=1
        summary[p]=dict(sourceDocuments=len(docs),sourceRoles={k:len(v) for k,v in roles.items()},filesUnique=len(sources),
                        rawClaims=counts,sourceAddresses=len(available),verification=groups,unlocated=missing)
    study.write_once(OUT/"source-audit.json",dict(panels=summary,originalSourceChecksums=len(hashes),previousTitleOverlap=0,
          crossPanelTitleOverlap=0,duplicateClaims=0,selection=study.filehash(OUT/"selection-lock.json"),
          rawLibraries=study.filehash(OUT/"libraries-lock.json"),sourceBuilder=study.filehash(Path(original.__file__)),
          adapter=study.filehash(Path(__file__))))
    print("Verified original table rows",summary,flush=True)


if __name__=="__main__":
    choose()
    # Reuse the unchanged whole-public-library builder; all write targets and the new prior registry are isolated.
    with patch.multiple(original,OUT=OUT,key=order,history=previous):
        original.build()
    audit()
