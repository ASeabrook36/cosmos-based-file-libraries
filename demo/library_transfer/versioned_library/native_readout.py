"""Render the primary paired native study and the separately frozen practical comparison."""

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import native,prepare,reader

LABELS={"flat":"Ordinary 500-token passages","near":"Passage and neighbor",
        "filtered":"Version-filtered passages and neighbors","inventory":"Filtering plus version inventory",
        "differences":"Inventory plus paired differences","inventoryOnly":"Flat default with listing inventory",
        "passageFirst":"Flat default with inventory and explicit two-version changes"}


def result_cell(z,arm):
    r=z["stats"][arm];return f'{r["fullySupported"]}/{r["n"]}'


def point(z):
    lo,hi=z["pairedClusterBootstrap95PP"]
    return f'{z["gainPP"]:+.1f} [{lo:+.1f}, {hi:+.1f}]'


def run():
    base=prepare.OUT
    primary=study.read(base/"supported-answers.json")
    op=study.read(base/"passage-first/results.json")
    broad=study.read(base/"authority-sensitivity/results.json")
    by=primary["groups"]
    notes=[
        "# Live answer evidence from 1,237 versioned files",
        "",
        "Two models each answered the same 48 questions using each of five readers. The legal library held 355 "
        "dated snapshots of UK statutory materials. The software library held 313 manual snapshots and 569 "
        "individual release notes. Each reader had the same 1,900-token opening, dated source labels, citation "
        "instructions and one answer turn. Queries were split evenly over six published types in each domain. "
        "This weights change and version-list questions far more heavily than many ordinary file libraries may see. "
        "Both domains came from VersionQA. [Frozen study design](../../../demo/library_transfer/versioned_library/protocol.md)",
        "",
        "| What the assistant received | Software supported | Legal supported | All supported | All correct | "
        "Mean evidence tokens | Mean full provider tokens |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for a in reader.ARMS:
        w=by["all"]["stats"][a]
        notes.append(f'| {LABELS[a]} | {result_cell(by["Software"],a)} | {result_cell(by["Legal"],a)} | '
                     f'{result_cell(by["all"],a)} | {w["correct"]}/{w["n"]} | {w["meanEvidenceTokens"]:,.0f} | '
                     f'{w["meanInput"]+w["meanOutput"]:,.0f} |')
    notes += [
        "",
        "Fully supported requires a reply that matches the published answer and supports each material claim "
        "with the supplied citation. Two blind assessments per unique answer and a third on disagreement supplied "
        "the grades. Byte-identical prompts on the same question and model share a physical answer. Every source "
        "opening, capture and grading session was replayed. The software and legal groups contained 122 and 140 "
        "distinct physical answer prompts respectively. [Paired accuracy and resource receipts](supported-answers.json)",
        "",
        "| Improvement from the full reader, percentage points [95% interval] | Software | Legal | "
        "Both, question clusters | Both, product or statute clusters |",
        "|---|---:|---:|---:|---:|",
    ]
    for a in reader.ARMS[:-1]:
        notes.append("| "+LABELS[a]+" | "+" | ".join(
            [point(by[d]["deltaVs"][a]) for d in ("Software","Legal","all")]+[point(broad["arms"]["all"][a])])+" |")
    notes += [
        "",
        "Question intervals keep both models together. The supplemental coarser intervals hold all questions "
        "about one product or statute together within domain. Both reflect this small, category-balanced study. "
        "[Authority definitions and sensitivity](authority-sensitivity/results.json)",
        "",
        "| Cohort | Ordinary passages | Neighbors | Version filters | Plus inventory | Plus differences |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    labels={"Software/luna":"Software, smaller model","Software/sol":"Software, larger model",
            "Legal/luna":"Legal, smaller model","Legal/sol":"Legal, larger model",
            "Change Retrieval (e)":"Questions asking about an explicit change",
            "Change Retrieval (i)":"Questions asking when a change occurred",
            "Version Listing & Inquiry":"Version listing and inventory","Version-Specific Content Retrieval":"Version-specific content",
            "Content Retrieval":"Ordinary content","Content Retrieval Complex":"Complex ordinary content",
            "key-correct":"Publisher validated the original answer","key-unaudited":"Publisher did not audit the answer",
            "paired-change-opening-differs":"Actual difference and inventory openings differed"}
    for k,v in labels.items():
        notes.append("| "+v+" | "+" | ".join(result_cell(by[k],a) for a in reader.ARMS)+" |")
    notes += ["","## A passage-first alternative","",
              "A separately frozen switch uses the ordinary flat search by default. It selects the source-backed list "
              "for seven questions. On four legal questions with two explicit, matched versions it can also open the "
              "paired differences. It treats the other 37 questions as ordinary flat searches. The following figures "
              "reuse the identical physical prompts and answers. The policy was frozen before native grades were opened, "
              "after earlier source-coverage results. [Original per-question choices](passage-first/protocol.json) "
              "· [Secondary results](passage-first/results.json)","",
              "| Reader | Software | Legal | Pooled supported |","|---|---:|---:|---:|"]
    for a in ("flat","inventoryOnly","passageFirst"):
        row=[op["summary"][d]["metrics"][a] for d in ("Software","Legal","all")]
        notes.append("| "+LABELS[a]+" | "+" | ".join(f'{v["fullySupported"]}/{v["n"]}' for v in row)+" |")
    notes += ["","## Runtime and source reliability","",
              "| Domain and reader | Mean full provider tokens | Mean displayed source tokens | "
              "Median / 95th-percentile answer seconds |","|---|---:|---:|---:|"]
    for d in ["Software","Legal"]:
        costs=study.read(native.stage(d)/"independent-resource-audit.json")
        for a in ("flat","near","filtered","inventory","differences"):
            v=costs["metrics"]["all"][a]
            notes.append(f'| {d}, {LABELS[a].lower()} | {v["totalProviderMean"]:,.0f} | '
                         f'{v["meanShownTokens"]:,.0f} | {v["p50Seconds"]:.1f} / {v["p95Seconds"]:.1f} |')
    notes += [
        "",
        "Wall times include the provider calls and their in-command retries, on shared infrastructure. Separately "
        "indexing differences added 16,475 distinct legal embeddings (25.3 MB of vectors) and 3,349 software embeddings "
        "(5.1 MB). Incremental embedding time was 1,135 s for legal and 129 s for software in the measured builds. "
        "An inventory alone can be built from source-backed version metadata. [Software time, tokens and quota checks]"
        "(../versioned-library-native-software/independent-resource-audit.json) · [Legal time, tokens and quota checks]"
        "(../versioned-library-native-legal/independent-resource-audit.json)",
        "",
        "The publisher judged 22 sampled keys correct, one wrong and one ambiguous. Another 24 had no prior "
        "independent publisher judgment. A separate source-only audit of ordinary-neighbor and paired-difference "
        "responses on the two disputed questions identified six fully grounded replies across eight logical answers, "
        "versus four fully supported under reference-aware grading. The four Kubernetes replies cautiously identified "
        "the oldest sampled release and declined to claim a definitive historical first occurrence. Both source-only "
        "reviewers accepted all four. On the other question, a causal claim about dropout exceeded the cited source. "
        "[Two independent source-only ballots and official grades](disputed-source-audit/results.json)",
        "",
        "A further audit verified consecutive version lineage. All 12 questions routed to differences showed at "
        "least one complete, genuinely changed before/after pair. One original legal version-list opening pooled "
        "different articles that shared a part number. A separate 69-question source-only check measures what "
        "preserving the full source name can fix. [Original Git identities and shown text](lineage-purity/readout.md) "
        "· [Independent scope study](inventory-scope/readout.md)",
    ]
    content="\n".join(notes)+"\n"; out=base/"native-readout.md"
    if out.is_file(): assert out.read_text()==content
    else: out.write_text(content)


if __name__=="__main__":
    run()
