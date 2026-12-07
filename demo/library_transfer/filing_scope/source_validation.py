"""Source-side validation of a previously hash-reserved sample of original finance questions."""
import gzip
import json
from pathlib import Path
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from demo.library_transfer.eval import study
from . import prepare


# Original physical PDF page numbers are one-based. The official evidence indices are zero-based.
# Alternate pages were independently read for the applicable statement, reported year and actual row operands.
NOTES = {
    "00746": ("ambiguous fiscal label", "Physical page 1 lists only common stock registered on Nasdaq. It covers the year ended January 28, 2023, which this issuer explicitly calls fiscal 2022 on physical pages 8, 37 and 59. The archive's 2023 label and the requested FY2023 are ambiguous against the issuer's period convention."),
    "03471": ("supported", "The May 31, 2020 column gives 5,121.3 million of current assets and 7,491.5 of current liabilities. Their ratio rounds to 0.68."),
    "00288": ("supported", "The January 28 and July 29, 2023 columns give 1,874 and 1,093 million. The decrease is 41.7%. The two values also appear together on the unmarked original physical page 3."),
    "04700": ("supported", "The 2016 income-statement column gives total cost of revenue of 32,780 million. The row and unit appear together."),
    "08286": ("supported", "The consolidated statement of operations for 2019 shows net income of 11,588 million. The three-year column header establishes which amount applies."),
    "01912": ("supported", "The whole-year segment descriptions on physical pages 3 and 4 show increases of 77% and 12% for Las Vegas Strip and regional operations, and a 44% decrease for MGM China. The three annotated excerpts occupy two physical pages."),
    "00080": ("unsupported magnitude", "The sign is positive. The 2022 balance sheet and the released transcription both give current assets of 57,517 million and current liabilities of 45,101 million. Their difference is 12,416 million. The reference adds an unsupported 1.6 billion."),
    "02024": ("supported", "Physical page 94 alone labels pension, health care and life benefits in millions and gives both 2024 amounts, 1,097 and 862. Physical page 63 describes accrual generally, so recovering both publisher pages is a stricter endpoint than establishing this answer."),
    "00070": ("supported", "The 2022 current-asset and current-liability totals on adjoining balance-sheet pages are 1,250 and 2,811 million. Their difference is negative 1,561 million."),
    "00705": ("supported", "The five-year facility changed from 3.8 to 4.2 billion on May 26. Physical page 2 also describes a separate 364-day facility with identical totals, so citing the right pair of numbers without the instrument does not establish the requested transaction."),
    "01009": ("supported", "The seven operating divisions are enumerated across physical pages 4 and 5, covering the regions in the released answer."),
    "03031": ("supported", "The December 31, 2021 balance sheet gives current assets of 19,815 million and current liabilities of 13,997 million, a positive difference of 5,818 million."),
}
ALTERNATES = {
    "03471": [("GENERALMILLS_2021_10K",[48],["5,121.3","7,491.5","2020"])],
    "04700": [("MICROSOFT_2017_10K",[49],["32,780","2016"]),("MICROSOFT_2018_10K",[51],["32,780","2016"])],
    "08286": [("AMAZON_2020_10K",[39],["11,588","2019"]),("AMAZON_2021_10K",[37],["11,588","2019"])],
    "00070": [("AMERICANWATERWORKS_2023Q2_10Q",[6,7],["1,250","2,811","2022"])],
    "03031": [("LOCKHEEDMARTIN_2022Q2_10Q",[5],["19,815","13,997","2021"]),("LOCKHEEDMARTIN_2022_10K",[65],["19,815","13,997","2021"])],
}


def tokens(text):
    return re.findall(r"[a-z]+|\d+(?:\.\d+)?",unicodedata.normalize("NFKC",text).lower().replace(",",""))


def grams(text):
    t=tokens(text)
    return set(zip(t,t[1:],t[2:]))


@lru_cache(maxsize=6)
def pages(blob):
    obj=json.loads(gzip.decompress((prepare.TEMP/"pages"/(blob+".json.gz")).read_bytes()))
    assert obj["blob"]==blob
    return obj["pages"]


def measure(source, key):
    t=grams(key)
    return round(len(t & source)/len(t),4) if t else 0


def run():
    out=prepare.OUT
    ids=study.read(out/"source-validation-reserve.json")["ids"]
    official={q["financebench_id"]:q for q in prepare.read_lines(prepare.QUEST)}
    docs={d["id"]:d for d in study.read(out/"documents.json")}
    data=[];rendered={}
    for uid in ids:
        q=official[uid]; short=uid[-5:]; d=docs[q["doc_name"]]; ps=pages(d["gitBlob"])
        page_grams=[grams(v) for v in ps]
        key_pages=[]
        for evidence in q["evidence"]:
            index=evidence["evidence_page_num"]; assert evidence["doc_name"]==d["id"] and 0<=index<len(ps)
            target=evidence["evidence_text_full_page"]
            scores=[measure(s,target) for s in page_grams]
            ranked=sorted(range(len(ps)),key=lambda i:-scores[i])
            key_pages.append(dict(index=index,pdfPage=index+1,fullTranscriptionSimilarity=scores[index],
                                  oneBasedInterpretation=scores[index-1] if index>0 else None,
                                  bestPhysicalPage=ranked[0]+1,runnerUp=scores[ranked[1]],
                                  excerptTrigramCoverage=measure(page_grams[index],evidence["evidence_text"]),
                                  exactNormalizedExcerpt=" ".join(tokens(evidence["evidence_text"])) in " ".join(tokens(ps[index])),
                                  originalPageSHA256=prepare.sha(ps[index].encode())))
        alt=[]
        for name,physical_pages,anchors in ALTERNATES.get(short,[]):
            other=docs[name]
            assert other["company"].lower()==d["company"].lower() and other["period"]!=d["period"]
            other_pages=pages(other["gitBlob"])
            body="\n".join(other_pages[n-1] for n in physical_pages)
            assert all(v in body for v in anchors)
            alt.append(dict(document=name,period=other["period"],physicalPages=physical_pages,originalBlob=other["gitBlob"],
                            originalPageSHA256=[prepare.sha(other_pages[n-1].encode()) for n in physical_pages],
                            confirmedSourceValues=anchors))
        flag,reason=NOTES[short]
        item=dict(id=uid,question=q["question"],originalDocument=d["id"],originalPeriod=d["period"],publishedAnswer=q["answer"],
                  sourceBlob=d["gitBlob"],evidence=key_pages,originalReferenceAssessment=flag,reason=reason,
                  confirmedAlternatePeriodProof=alt)
        f=prepare.TEMP/"independent-render"/(d["id"]+".png")
        if f.is_file():
            rendered[d["id"]]=dict(firstMarkedPhysicalPage=key_pages[0]["pdfPage"] if short!="02024" else 94,
                                    sourceVisualSHA256=study.filehash(f))
        data.append(item)
    evidence=[e for r in data for e in r["evidence"]]
    counter=Counter(r["originalReferenceAssessment"] for r in data)
    receipt=dict(reserve=study.filehash(out/"source-validation-reserve.json"),upstreamCommit=prepare.REV,
                 sourceProjection=study.filehash(out/"source-audit.json"),sourceValidationCode=study.filehash(Path(__file__)),
                 n=len(data),evidenceRecords=len(evidence),distinctTargetPages=sum(len({e["pdfPage"] for e in r["evidence"]}) for r in data),
                 zeroBasedIndexBest=sum(e["pdfPage"]==e["bestPhysicalPage"] for e in evidence),assessments=counter,
                 casesWithVerifiedAlternateReportingPeriod=sum(bool(r["confirmedAlternatePeriodProof"]) for r in data),
                 alternativesCaveat="Conservative lower bound. Verified selected alternatives by checking the statement name, date column and original operands in other years of the same issuer. A question with no listed alternative was not proven to have no other valid source.",
                 visualChecks=rendered,rows=data)
    study.write_once(out/"official-source-validation.json",receipt)
    text=["# Independent check of original filing evidence",
          "Twelve questions were selected by hash from all 150 natural questions before inspecting any reference material. The audit used original file projections and the official annotations. It had no access to retrieval rankings or model answers.",
          f"The {len(evidence)} marked excerpts refer to {receipt['distinctTargetPages']} physical target pages. On {receipt['zeroBasedIndexBest']}/{len(evidence)} the strongest full-page transcription match anywhere in the PDF was the zero-based official index plus one. The PayPal balance sheet, Verizon benefit table and Ulta cover were also checked as rendered original PDF pages.",
          "Ten reference answers were supported as stated. The PayPal key gets the sign right but gives an unsupported $1.6 billion of 2022 working capital. The original totals give $12.416 billion. The Ulta cover lists common stock only, but the period ended January 28, 2023 is explicitly called fiscal 2022 by the issuer. The question calls it FY2023.",
          "At least five of the twelve have complete proof in another reporting year's original filing from the same issuer, including comparative columns in later Microsoft and Amazon income statements. All alternative coordinates and original operand witnesses are recorded. The Best Buy cash amounts also recur on another page of the same filing. For Verizon one marked page establishes both values by itself while another gives background. A correct file/page hit can also be insufficient: PepsiCo describes two similar credit facilities on one page, each with the same $400 million change.",
          "[Source-by-source original checks and alternative pages](official-source-validation.json) · [Question selection](source-validation-reserve.json)"]
    (out/"official-source-validation.md").write_text("\n\n".join(text)+"\n")
    print(receipt["n"],receipt["evidenceRecords"],receipt["zeroBasedIndexBest"],counter,receipt["casesWithVerifiedAlternateReportingPeriod"])


if __name__=="__main__":
    run()
