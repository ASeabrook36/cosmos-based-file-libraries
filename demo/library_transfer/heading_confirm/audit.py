"""Independently replay selected publisher labels, source identities, full addresses and link roles."""
import gzip
import json
import time
import unicodedata
from collections import Counter, defaultdict

from demo.library_transfer.claim_evidence import page, select
from demo.library_transfer.eval import study
from demo.library_transfer.heading_confirm import prepare
from demo.library_transfer.mixed_relationships import selection_common


def audit():
    root = prepare.OUT
    while not (root / "libraries-lock.json").exists():
        time.sleep(10)
    lock = study.read(root / "libraries-lock.json")
    chosen = study.read(root / "selection-lock.json")
    prior = prepare.history()
    seen = set(prior["titles"])
    past = set(prior["claims"])
    out = {}
    for panel, (release, digest) in select.RELEASES.items():
        base = root / panel
        docs = study.read(base / "library.json")
        roles = study.read(base / "eval/source-roles.json")
        rubrics = study.read(base / "eval/claims.json")
        cases = study.read(base / "questions.json")
        ids = {r["originalId"]: r for r in rubrics}
        assert len(ids) == len(cases) == 48
        assert all(set(r) == {"id","claim"} for r in cases)
        assert [r["id"] for r in cases] == [r["id"] for r in rubrics]
        refs = chosen["panels"][panel]
        assert refs["reserved"] == [r["id"] for r in rubrics[:12]+rubrics[32:36]]
        counts = Counter()
        processed = set()
        orig = select.DATA / f"feverous-{release}.jsonl"
        assert study.filehash(orig) == digest
        for line in orig.open():
            r = json.loads(line)
            if r.get("id") not in ids:
                continue
            selected=ids[r["id"]]
            assert all(r[k] == selected[k] for k in ("claim","label","evidence"))
            key=selection_common.norm(r["claim"])
            assert key not in past
            past.add(key)
            processed.add(r["id"]);counts[selected["cohort"]+"/"+r["label"]]+=1
        assert processed == set(ids)
        available, targets_found = set(), {}
        destination = defaultdict(set)
        byte_count = 0
        for doc in docs:
            raw = gzip.decompress((base / "sources" / (doc["sha256"]+".json.gz")).read_bytes())
            assert select.digest(raw)==doc["sha256"]
            byte_count+=len(raw)
            src=json.loads(raw)
            name=select.title(src["title"])
            canonical=selection_common.title(name)
            assert canonical not in seen
            seen.add(canonical)
            body=page.build(src)
            available.update(unicodedata.normalize("NFC",src["title"]+"_"+k) for k,e in body["elements"].items()
                             if e["start"]<e["end"])
            for u in body["units"]:
                destination[name].update(select.title(t.split("#",1)[0]) for t in u["links"] if t.split("#",1)[0])
            for k in src["order"]:
                if k.startswith("section_"):destination[name].update(select.title(t.split("#",1)[0]) for t in page.visible(src[k]["value"])[1] if t.split("#",1)[0])
            targets_found[name] = doc["sha256"]
        assert set(targets_found)==set(roles["target"])|set(roles["linked"])|set(roles["unrelated"])
        assert len(roles["linked"])==40 and len(roles["unrelated"])==160
        targetset=set(roles["target"])
        targetnorm={selection_common.title(t) for t in targetset}
        links={selection_common.title(t) for origin in targetset for t in destination[origin]}
        for target,origins in roles["linked"].items():
            assert origins and all(target in destination[origin] for origin in origins)
        for random in roles["unrelated"]:
            assert selection_common.title(random) not in links
            assert all(selection_common.title(t) not in targetnorm for t in destination[random])
        eligible=Counter(); problems=[]; alternatives=0
        for r in rubrics:
            content_ok=full_ok=False
            for alt in r["evidence"]:
                alternatives+=1
                content={unicodedata.normalize("NFC",v) for v in alt["content"]}
                context={unicodedata.normalize("NFC",v) for group in alt["context"].values() for v in group}
                if content and content <= available:content_ok=True
                if content and content|context <= available:full_ok=True
                if (content|context)-available:problems.append({"id":r["id"],"missing":sorted((content|context)-available)})
            eligible[r["cohort"]+"/anyCompleteContentSet"]+=content_ok
            eligible[r["cohort"]+"/anyCompleteSourceAndContext"]+=full_ok
        out[panel] = dict(sourceDocuments=len(docs),sourceBytes=byte_count,uniqueAddresses=len(available),
                          rawClaims=len(cases),totalAlternatives=alternatives,sourceRoles={k:len(v) for k,v in roles.items()},
                          eligibility=eligible,unlocatedElements=problems,labelCounts=counts)
    study.write_once(root/"source-audit.json",dict(panels=out,previousFeverousTitles=len(prior["priorFeverousTitles"]),
                     currentPreviousNormalizedOverlap=0,duplicateClaimOrDocumentTitles=0,neutralQueryFields=["id","claim"],
                     libraryLock=study.filehash(root/"libraries-lock.json"),selectionLock=study.filehash(root/"selection-lock.json")))
    print(out,flush=True)


if __name__=="__main__":
    audit()
