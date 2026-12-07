"""Prepare source-disjoint original claims and cross-validated raw pages for heading transfer."""
import gzip
import hashlib
import json
import re
import subprocess
import zipfile
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.claim_evidence import library, page, search, select
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships import selection_common as old
from demo.library_transfer.paper_replication.selection import UNSUITABLE

OUT = study.RECORDS / "heading-confirm"
HERE = Path(__file__).parent
SEED = "new-heading-confirmation-20261207-v1/"


def key(tag, ident):
    return select.digest(SEED + tag + "/" + str(ident))


def history():
    f = OUT / "prior-titles-and-questions.json.gz"
    if f.is_file():
        return search.load(f)
    earlier = study.read(study.RECORDS / "mixed-relationships/selection-history.json")
    titles = set(earlier["titles"]) | set(earlier.get("priorLinkedTargets", {}))
    claims = set(earlier["questions"])
    historical = set()
    for p in "AB":
        prev = select.OUT / p
        hist = {old.title(x["title"]) for x in study.read(prev / "library.json")}
        assert not historical & hist
        historical.update(hist)
        claims.update(old.norm(x["claim"]) for x in study.read(prev / "questions.json"))
    assert len(historical) == 951
    titles.update(historical)
    # Read only neutral source identities or prior question strings, never any reader output.
    names = ("library.json", "files.json", "documents.json", "neutral.json", "provenance.json",
             "selection.json", "questions.json", "selection-titles.json", "prior-titles.json", "extra-documents.json")
    cmd = ["rg", "--files", "--hidden", "-g", "!**/sessions/**", "-g", "!**/heading-confirm/**"]
    for name in names:
        cmd.extend(["-g", name])
    files = subprocess.run([*cmd, str(study.RECORDS)], capture_output=True, check=True, text=True).stdout.splitlines()
    snap = {}
    def collect(obj):
        if isinstance(obj, dict):
            for k,v in obj.items():
                if k in {"title","rootTitle","page_title","document_title","articleTitle","paperTitle"} and isinstance(v,str):
                    titles.add(old.title(v))
                elif k in {"question","claim"} and isinstance(v,str):
                    claims.add(old.norm(v))
                elif k not in {"answer","evidence","facts","context","sourceText","text","tokens","units","body","original"}:
                    collect(v)
        elif isinstance(obj,list):
            for x in obj:
                collect(x)
    for name in sorted(files):
        path = Path(name)
        if path.name not in names or "sessions" in path.parts or OUT in path.parents:
            continue
        sha = study.filehash(path)
        if sha in snap:
            continue
        snap[sha] = str(path.relative_to(study.RECORDS))
        data = study.read(path)
        if path.name in {"prior-titles.json","selection-titles.json"} and isinstance(data,list):
            titles.update(old.title(x) for x in data if isinstance(x,str))
        else:
            collect(data)
    result = dict(titles=sorted(titles - {""}), claims=sorted(claims - {""}),
                  priorFeverousTitles=sorted(historical), neutralManifests=snap)
    search.store(f,result)
    return result


def choose():
    if (OUT/"selection-lock.json").exists():
        return
    OUT.mkdir(exist_ok=True)
    prior = history()
    taken = set(prior["titles"])
    seen = set(prior["claims"])
    by_panel = {}
    for p,(split,sha) in select.RELEASES.items():
        path=select.DATA/f"feverous-{split}.jsonl"
        assert study.filehash(path)==sha
        with path.open() as inp:
            rows=[r for line in inp if (r:=json.loads(line)).get("claim","").strip()]
        rows.sort(key=lambda r:key("order/"+p,r["id"]))
        neutral, rubrics, targets, reserve = [], [], set(), []
        for cohort,n,keep in (("natural",32,12),("section_context",16,4)):
            count=0
            for r in rows:
                text=r["claim"].strip(); phrase=old.norm(text)
                if phrase in seen or UNSUITABLE.search(text):
                    continue
                sources={select.parse_ref(k)[0] for v in r["evidence"] for k in v["content"]}
                norm={old.title(t) for t in sources}
                if not norm or norm & taken or any(UNSUITABLE.search(t) for t in sources):
                    continue
                if cohort=="section_context" and not any(
                    select.parse_ref(k)[1]=="section" for v in r["evidence"] for values in v["context"].values() for k in values
                ):
                    continue
                uid=key("public/"+p,r["id"])[:20]
                neutral.append(dict(id=uid,claim=text))
                rubrics.append(dict(id=uid,originalId=r["id"],claim=text,label=r["label"],evidence=r["evidence"],cohort=cohort))
                if count<keep:reserve.append(uid)
                targets.update(sources);taken.update(norm);seen.add(phrase);count+=1
                if count == n:break
            assert count==n
        panel=OUT/p
        for name,v in (("questions.json",neutral),("eval/claims.json",rubrics),("selection-titles.json",sorted(targets))):
            study.write_once(panel/name,v)
        by_panel[p]=dict(release=sha,archive=split,natural=32,sectionContext=16,
                         evidencePages=len(targets),reserved=reserve,reservedNatural=reserve[:12],reservedSection=reserve[12:],
                         files={k:study.filehash(panel/k) for k in ("questions.json","eval/claims.json","selection-titles.json")})
    study.write_once(OUT/"selection-lock.json",dict(panels=by_panel,protocol=study.filehash(HERE/"protocol.md"),
                     implementation=study.filehash(Path(__file__)),sourceHistory=study.filehash(OUT/"prior-titles-and-questions.json.gz"),
                     priorTitles=len(prior["titles"]),priorWording=len(prior["claims"]),previousFeverous=len(prior["priorFeverousTitles"])))
    print("Frozen questions", {p:(m["evidencePages"],len(m["reserved"])) for p,m in by_panel.items()},flush=True)


def locate(needed, members):
    by_member=defaultdict(set)
    for member in members:
        index=library.CACHE/(Path(member).stem+"-titles.jsonl.gz")
        for line in gzip.decompress(index.read_bytes()).splitlines():
            name=select.title(json.loads(line))
            if name in needed:by_member[member].add(name)
    found={}
    for result in library.ordered_results(list(by_member), by_member.values(), False):
        for title, doc in result["found"].items():
            if title in found and found[title]!=doc:
                raise ValueError(f"Ambiguous archive title {title}")
            found[title]=doc
    return found


def linked(doc):
    original=json.loads(library.read_blob(doc))
    projection=page.build(original)
    # Also inspect the original displayed title/section fields when they themselves contain links.
    targets={v for u in projection["units"] for v in u["links"]}
    for k in original["order"]:
        if k.startswith("section_"):targets.update(page.visible(original[k]["value"])[1])
    return {select.title(v.split("#",1)[0]) for v in targets if v.split("#",1)[0]}


def build():
    if (OUT/"libraries-lock.json").exists():return
    prev=study.read(select.OUT/"libraries-lock.json")
    assert library.ARCHIVE.stat().st_size==prev["archiveBytes"]==library.SIZE
    with library.ARCHIVE.open("rb") as f:assert hashlib.file_digest(f,"sha256").hexdigest()==prev["archiveSHA256"]
    with zipfile.ZipFile(library.ARCHIVE) as a:
        members=sorted(x for x in a.namelist() if re.fullmatch(r"FeverousWikiv1/wiki_\d+\.jsonl",x))
    assert len(members)==prev["members"]
    neutral=study.read(OUT/"selection-lock.json")
    taken=set(history()["titles"])
    targets={p:set(study.read(OUT/p/"selection-titles.json")) for p in "AB"}
    wanted=set.union(*targets.values())
    assert not ({old.title(t) for t in wanted}&taken)
    docs=locate(wanted,members)
    missing={p:sorted(targets[p]-docs.keys()) for p in "AB"}
    # Keep absent selections visibly; a missing original would block the promised whole-file library.
    if any(missing.values()):
        study.write_once(OUT/"missing-originals.json",missing);raise ValueError(f"Unrecoverable original titles: {missing}")
    taken.update(old.title(t) for t in wanted)
    pointers={}
    linked_candidates={}
    for p in "AB":
        pointers[p]=defaultdict(list)
        for t in sorted(targets[p]):
            for name in linked(docs[t]):pointers[p][name].append(t)
        linked_candidates[p]=sorted((n for n in pointers[p] if old.title(n) not in taken and not UNSUITABLE.search(n)),
                                    key=lambda n:key("linked/"+p,n))[:180]
    linkdocs=locate(set().union(*linked_candidates.values()),members)
    randoms={}
    for path in sorted(library.CACHE.glob("index-wiki_*.json")):
        randoms.update(study.read(path)["candidates"])
    by_panel={}
    for p in "AB":
        picked=[]
        for n in linked_candidates[p]:
            if n in linkdocs and old.title(n) not in taken:
                picked.append(n);taken.add(old.title(n))
            if len(picked)==40:break
        assert len(picked)==40
        by_panel[p]={"target":sorted(targets[p]),"linked":picked}
    for p in "AB":
        other=[]
        norm_targets={old.title(t) for t in targets[p]}
        forward={old.title(t) for t in pointers[p]}
        for n in sorted(randoms,key=lambda t:key("unrelated/"+p,t)):
            if old.title(n) in taken or old.title(n) in forward:continue
            if any(old.title(t) in norm_targets for t in linked(randoms[n])):continue
            other.append(n);taken.add(old.title(n))
            if len(other)==160:break
        assert len(other)==160
        by_panel[p]["random"]=other
    m={}
    for p,roles in by_panel.items():
        base=OUT/p; src=base/"sources";src.mkdir(exist_ok=True)
        all_docs=[source[t] for label,source in (("target",docs),("linked",linkdocs),("random",randoms)) for t in roles[label]]
        assert len({d["sha256"] for d in all_docs})==len(all_docs)
        for d in all_docs:
            raw=library.read_blob(d);dest=src/(d["sha256"]+".json.gz")
            if not dest.exists():dest.write_bytes(gzip.compress(raw,compresslevel=5,mtime=0))
            assert gzip.decompress(dest.read_bytes())==raw and select.title(json.loads(raw)["title"])==d["title"]
        study.write_once(base/"library.json",sorted(all_docs,key=lambda d:key("index",d["sha256"])))
        study.write_once(base/"eval/source-roles.json",dict(target=roles["target"],linked={t:pointers[p][t] for t in roles["linked"]},
                                                          unrelated=roles["random"]))
        m[p]=dict(library=study.filehash(base/"library.json"),sourceRoles=study.filehash(base/"eval/source-roles.json"),
                  verifiedEvidenceSources=len(roles["target"]),randomSources=160,linkedSources=40,missingTargets=[],
                  selection=neutral["panels"][p]["release"],documents=len(all_docs),sourceBytes=sum(len(library.read_blob(d)) for d in all_docs))
    study.write_once(OUT/"libraries-lock.json",dict(archiveSHA256=prev["archiveSHA256"],archiveBytes=library.SIZE,
                     members=len(members),source=prev["source"],code=study.filehash(Path(__file__)),panels=m,
                     disjointTitles=True,verifiedCrossPanelSourceOverlap=0,previousFeverousTitleOverlap=0))
    print("Whole source libraries locked",m,flush=True)


if __name__=="__main__":
    choose()
    build()
