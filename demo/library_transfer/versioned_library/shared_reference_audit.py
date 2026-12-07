"""Reconstruct independent human source judgments for the fresh quote-compression holdout."""

import hashlib
from collections import Counter
import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import prepare,materials

OUT=study.root_for("shared-revision-reading")/"independent-reference-audit"
JUDGMENTS={
    "L091a9a004675b38e74":(
        "supported","The two named versions show the original earnings wording and the additional section 226A phrase. "
        "The comparison is explicitly between those two dated texts.",
        [("part_7A_2011-07-19.md",1053,1057),("part_7A_2014-04-06.md",1078,1084)]),
    "L0b9634fc57b7a115b4":(
        "supported_with_snapshot_scope","Paragraph 78 is live in 2005 and marked omitted in the deposited 17 July 2013 text. "
        "The note records a Finance Act amendment and conditions its effect on a separate provision. The date safely "
        "identifies the earliest supplied omitted snapshot. The note alone does not independently fix every legal effective date.",
        [("schedule_2_part_9_2005-04-06.md",166,172),("schedule_2_part_9_2013-07-17.md",185,191)]),
    "L0181e4a9bf54e9b592":(
        "materially_misleading","The question gives no date or company subtype. The earlier statute says £3 million, but "
        "the April 2026 snapshot changes the general ceiling to £6 million and keeps £3 million for specified Northern "
        "Ireland companies. An unqualified £3 million matches the release key and understates the later general ceiling.",
        [("schedule_5_part_2_2003-04-06.md",80,85),("schedule_5_part_2_2014-04-06.md",94,100),
         ("schedule_5_part_2_2026-04-06.md",94,102)]),
    "L12499c2e1210fe6072":(
        "supported","The amendment transfers functions from the standards committee to the head of paid service and adds "
        "the consultation duty and its same-person exception. More precisely the substitution appears in the amendment "
        "to subsection (1), introduced by paragraph 4(2)(a) of the schedule.",
        [("schedule_4_part_1_2022-05-05.md",36,46),("schedule_4_part_1_2022-05-05.md",50,64),("schedule_4_part_1_2022-05-05.md",84,90)]),
    "L159e08c44ceb3dc220":(
        "supported","The deposited Equality Act Schedule 3 Part 7 series has three dates. The earliest is 1 October 2010, "
        "which answers the expressly library-scoped question.",[]),
    "L0b0321820b8a10ade4":(
        "supported","The 17 July 2013 source lists paragraphs 16, 17, 18 and 20 with the four conditions in the "
        "published answer. The query gives the date and precise Schedule and Part.",[("schedule_4_part_4_2013-07-17.md",10,19)]),
    "S114e5164a0bd79aad3":(
        "supported","The named Docker Engine release notes explicitly identify the default-policy addition and its "
        "compatibility rationale, with an upstream change reference. The release-specific key is directly supported.",
        [("docker_engine_20.10.10.md",20,24)]),
    "S1301123da492356df4":(
        "supported_with_snapshot_scope","The v1.32 sample shows the old unweighted structure and placeholder selector. "
        "In v1.33 the sample adds weight 100 and the nested podAffinityTerm with the named label. This locates the first "
        "matching deposited minor-version snapshot. No original commit or precise patch release is established.",
        [("node-overprovisioning_v132.md",92,97),("node-overprovisioning_v133.md",92,99)]),
    "S0619335f86ea8dd172":(
        "materially_misleading","The boolean return is supported across versions and is what the question requests. "
        "The extra Buffer-only assertion holds in the older 4.x manual, but the 11.x manual also accepts TypedArray "
        "and DataView for the same lowercase instance method. Answering the return-value question without this "
        "unrequested compatibility condition can be fully supported.",
        [("crypto_4x.md",84,90),("crypto_11x.md",152,159)]),
    "S04c07f8bf604949331":(
        "supported","The supplied Python 3.8 command-line reference enumerates UTF-8 regardless of locale, system and "
        "stream behavior, surrogateescape versus backslashreplace, strict file-open errors and the environment override. "
        "The scope is UTF-8 mode as documented in that snapshot.",
        [("cmdline_38.md",770,800)]),
    "S1f90b1e5363b4d5ad8":(
        "supported","Version 17 is the smallest of the 29 deposited Java JDK release-note labels. The question asks "
        "what is present in the library, so this inventory establishes the requested minimum.",[]),
    "S066d166c7be55ec56c":(
        "supported","The pandas 3.0 source signature and parameter description both give pandas as the default parser "
        "and list the Python parser as the strict-syntax alternative.",[("eval_30.md",4,8),("eval_30.md",41,51)]),
}


def run():
    plan=study.read(OUT/"plan.json")
    assert {r["id"] for r in plan["selected"]}==JUDGMENTS.keys()
    results=[]
    for r in plan["selected"]:
        d=r["domain"]; root=prepare.raw(d);docs=study.read(prepare.OUT/d/"documents.json")
        ann=pq.read_table(prepare.DATA/d/"evaluation/evaluation_set.parquet").to_pylist()[r["evaluationRow"]]
        assert ann.get("question",ann.get("Question"))==r["question"]
        verdict,why,required=JUDGMENTS[r["id"]]
        # Several statutes use the same physical basename, so also constrain the exact original legal authority.
        authority={"L091a9a004675b38e74":"income_tax_earnings_pensions_act_2003",
                   "L0b9634fc57b7a115b4":"income_tax_earnings_pensions_act_2003",
                   "L0181e4a9bf54e9b592":"income_tax_earnings_pensions_act_2003",
                   "L12499c2e1210fe6072":"localism_act_2011","L0b0321820b8a10ade4":"income_tax_earnings_pensions_act_2003"}.get(r["id"])
        if not required:
            series="equality_act_2010__schedule_3_part_7" if d=="Legal" else "java_jdk"
            inventory=[doc for doc in docs if doc["series"]==series]
            inventory.sort(key=lambda doc:materials.ordinal(doc["version"]))
            assert len(inventory)==(3 if d=="Legal" else 29)
            required=[(doc["path"].rsplit("/",1)[-1],1,4) for doc in inventory]
        locs=[]
        for filename,a,b in required:
            candidates=[x for x in docs if x["path"].endswith("/"+filename) and (not authority or x["category"]==authority)]
            assert len(candidates)==1,(r["id"],filename)
            doc=candidates[0];blob=(root/doc["path"]).read_bytes();lines=blob.decode().splitlines()
            assert 1<=a<=b<=len(lines)
            assert hashlib.sha1(b"blob "+str(len(blob)).encode()+b"\0"+blob).hexdigest()==doc["blob"]
            locs.append(dict(path=doc["path"],gitBlob=doc["blob"],releaseCommit=prepare.REVISIONS[d],version=doc["version"],
                             startLine=a,endLine=b,quoteSHA256=prepare.digest("\n".join(lines[a-1:b]))))
        results.append(dict(id=r["id"],domain=d,category=r["category"],question=r["question"],
                            reference=ann.get("answer",ann.get("Answer")),decision=verdict,reason=why,locations=locs))
    study.write_once(OUT/"review.json",dict(planSHA256=study.filehash(OUT/"plan.json"),counts=dict(Counter(r["decision"] for r in results)),
                    rows=results,scope="Source-only independent check on twelve hash-picked published keys. "
                         "No answers, openings, held-out search scores or other judges were consulted."))
    print(Counter(r["decision"] for r in results))


if __name__=="__main__":
    run()
