"""Independently relocate page-broken expert source marks within the same confirmed original filing."""
import gzip
import hashlib
import json
from pathlib import Path
from collections import Counter
from time import sleep
from demo.library_transfer.eval import study
from demo.library_transfer.filing_scope import index as filing
from demo.library_transfer.filing_scope import prepare as fp,search as base,score as original
from demo.library_transfer.financial_pdf_rows.answerability import addresses
from demo.library_transfer.financial_pdf_rows.scoped import finqa_feasibility
from demo.library_transfer.geometry.report import table
from . import prepare,evidence


def norm(s):
    return " ".join(finqa_feasibility.words(s))


def authentic(pub,oid,lines,text):
    kind,_,idx=oid.partition("_")
    if not idx.isdigit():return False
    i=int(idx)
    if kind=="text":
        docs=pub["pre_text"]+pub["post_text"]
        if i>=len(docs):return False
        wanted=norm(docs[i]).split();actual=" "+norm(text)+" "
        if len(wanted)<5:return False
        if " "+" ".join(wanted)+" " in actual:return True
        if len(wanted)<14:return False
        hits=[j for j in range(len(wanted)-6) if " "+" ".join(wanted[j:j+7])+" " in actual]
        return bool(hits) and max(hits)-min(hits)>=7
    if kind!="table" or i>=len(pub["table"]) or not pub["table"][i]:return False
    row=pub["table"][i];label=evidence.tokenized(str(row[0]));vals=set(v for s in row[1:] for v,_,_ in evidence.amounts(str(s)))
    if not label or not vals:return False
    for a,s,ws in lines:
        if not evidence.term_span(ws,label):continue
        common=vals&{v for v,_,_ in evidence.amounts(s)}
        if len(common)>=2 or (len(vals)==1 and len(label)>=3 and common):return True
    return False


def evaluate(parts,ranges):
    def reaches(candidate,which):
        p,w=candidate;sp=w[which]
        return bool(sp) and all(any(a<=x and y<=b for a,b in ranges.get(p,[])) for x,y in sp)
    marks=parts["byMark"];args=parts["byArg"]
    def each(group,which):
        matched=[any(reaches(v,which) for v in vv) for vv in group.values()]
        return any(matched),bool(matched) and all(matched)
    anymark,allmark=each(marks,"base");anyarg,allarg=each(args,"base");_,allqual=each(args,"qualified")
    return dict(anyMark=anymark,allMarks=allmark,anyProgram=anyarg,allProgram=allarg,allProgramQualified=allqual,completeJoint=bool(allqual and allmark))


def run():
    out=prepare.OUT;dest=out/"acknowledged-alternate-pages";dest.mkdir(exist_ok=True)
    study.write_once(dest/"design.json",dict(code=study.filehash(Path(__file__)),selection=study.filehash(out/"selection.json"),
        reading="Independent source reviewers highlighted an original annual-report page break. Before opening the primary held-out reader outcomes, keep the previously mapped page and accept source alternatives in at most three original pages on either side. Require the expert marked narrative sentence/at least two separated exact seven-word anchors, or an original marked row label plus >=2 distinct printed values or a >=3-word label with its sole original amount. Only witnessed rows/sentences contribute. Same file, same readers, unchanged natural questions; no guessed page passed to the primary whole-filing search. Tabulate all cases and the independent audit quality sensitivity separately."))
    refs=study.read(out/"source-keys.json");qs=study.read(out/"questions.json");docs=study.read(fp.OUT/"documents.json");pg=base.PageView(docs)
    raw={r["id"]:r for split in ("dev","test") for r in study.read(finqa_feasibility.ARCHIVE/("finqa-"+split+".json"))}
    keys={};locations={}
    for q in qs:
        uid=q["id"];pub=raw[uid];orig=refs[uid]["accepted"];center=q["physicalPage"]-1;pages=filing.pages(q["blob"])
        marks={k:[(center,w) for w in vv] for k,vv in orig["sourceMarks"].items()}
        arg={k:[(center,w) for w in vv] for k,vv in orig["byArg"].items()}
        sources={}
        for p in range(max(0,center-3),min(len(pages),center+4)):
            if p==center:continue
            text=pages[p];ls=evidence.lines(text);allowed={k for k in marks if authentic(pub,k,ls,text)}
            if not allowed:continue
            sources[str(p+1)]=sorted(allowed)
            for oid in allowed:
                kind,_,idx=oid.partition("_");i=int(idx)
                vv=evidence.table_entry(ls,pub["table"],i) if kind=="table" else evidence.narrative_entry(ls,(pub["pre_text"]+pub["post_text"])[i])
                marks[oid].extend((p,w) for w in vv)
                for w in vv:
                    if w["value"] in arg:arg[w["value"]].append((p,w))
        keys[uid]=dict(byMark=marks,byArg=arg);locations[uid]=dict(primary=center+1,alternativePublisherMarks=sources)
    study.write_once(dest/"source-keys.json",dict(proofs=keys,locations=locations,lock=study.filehash(dest/"design.json")))
    while not (out/"bm25-search.json").exists():sleep(5)
    cases=[];seals=study.read(out/"bm25-search.json")["receipts"]
    for q in qs:
        case=q["id"];f=out/"bm25"/seals[case]["file"];assert study.filehash(f)==seals[case]["sha256"]
        packet=json.loads(gzip.decompress(f.read_bytes()));blob=q["blob"];center=q["physicalPage"]-1
        pages=filing.pages(blob);all_ranges={p:[(0,len(pages[p]))] for p in range(max(0,center-3),min(len(pages),center+4))}
        r=dict(id=case,possible=evaluate(keys[case],all_ranges),scopes={})
        for scope,data in packet["scopes"].items():
            r["scopes"][scope]={}
            for name,v in data["views"].items():
                original.unpack(v,pg,docs);ranges={p:rr for (b,p),rr in addresses(v["blocks"],docs).items() if b==blob}
                r["scopes"][scope][name]=evaluate(keys[case],ranges)
        cases.append(r)
    mets=["allMarks","allProgram","allProgramQualified","completeJoint"]
    groups={"all":cases}
    rev=[]
    for i in (1,2):
        f=out/"source-audit"/f"review-{i}.json"
        if f.exists():rev+=study.read(f)
    if len(rev)==8:
        disputed={r["id"] for r in rev if r["published"]!="usable"}
        groups["excluding 3 independently suspect publisher/page keys"]=[r for r in cases if r["id"] not in disputed]
    result={}
    for group,g in groups.items():
        result[group]=dict(n=len(g),possible={m:sum(r["possible"][m] for r in g) for m in mets},scopes={s:{a:{m:sum(r["scopes"][s][a][m] for r in g) for m in mets} for a in g[0]["scopes"][s]} for s in g[0]["scopes"]})
    study.write_once(dest/"bm25.json",dict(source=study.filehash(dest/"source-keys.json"),cases=cases,groups=result))
    lines=["# Accounting for original PDF pagination","When independently authored FinQA report pages and the uploaded original annual PDFs have different page boundaries, the corresponding issuer and filing can be right even if a marked sentence lands on the neighboring physical page. This supplementary score preserves the original source and accepts separately verified row or sentence matches on up to three additional pages on either side. No changed page entered the active-filing retrieval. All 59 original questions remain primary.",
           table(["Full-filing reader","Every marked source","Every program input","Every qualified input","Joint"],[[a,*[v[m] for m in mets]] for a,v in result['all']['scopes']['filing'].items()]),
          "The source-side audit also found questions where the proposed calculation and literal wording differ. The all-case result remains primary. The JSON separately excludes the three independently disputed original page/answer keys from the eight audited examples.",
          "[Alternative source addresses and spans](source-keys.json) · [Every paired filing and page result](bm25.json)"]
    (dest/"bm25.md").write_text("\n\n".join(lines)+"\n");print(result["all"]["possible"],result["all"]["scopes"]["filing"]["printedYear-headers"],flush=True)

if __name__=="__main__":run()
