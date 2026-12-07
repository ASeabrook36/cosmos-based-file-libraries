# Live answer evidence from 1,237 versioned files

Two models each answered the same 48 questions using each of five readers. The legal library held 355 dated snapshots of UK statutory materials. The software library held 313 manual snapshots and 569 individual release notes. Each reader had the same 1,900-token opening, dated source labels, citation instructions and one answer turn. Queries were split evenly over six published types in each domain. This weights change and version-list questions far more heavily than many ordinary file libraries may see. Both domains came from VersionQA. [Frozen study design](../../../demo/library_transfer/versioned_library/protocol.md)

| What the assistant received | Software supported | Legal supported | All supported | All correct | Mean evidence tokens | Mean full provider tokens |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary 500-token passages | 22/48 | 20/48 | 42/96 | 46/96 | 1,900 | 14,501 |
| Passage and neighbor | 24/48 | 24/48 | 48/96 | 51/96 | 1,900 | 14,501 |
| Version-filtered passages and neighbors | 30/48 | 29/48 | 59/96 | 61/96 | 1,873 | 14,470 |
| Filtering plus version inventory | 37/48 | 33/48 | 70/96 | 72/96 | 1,873 | 14,471 |
| Inventory plus paired differences | 39/48 | 33/48 | 72/96 | 75/96 | 1,873 | 14,480 |

Fully supported requires a reply that matches the published answer and supports each material claim with the supplied citation. Two blind assessments per unique answer and a third on disagreement supplied the grades. Byte-identical prompts on the same question and model share a physical answer. Every source opening, capture and grading session was replayed. The software and legal groups contained 122 and 140 distinct physical answer prompts respectively. [Paired accuracy and resource receipts](supported-answers.json)

| Improvement from the full reader, percentage points [95% interval] | Software | Legal | Both, question clusters | Both, product or statute clusters |
|---|---:|---:|---:|---:|
| Ordinary 500-token passages | +35.4 [+18.8, +52.1] | +27.1 [+6.2, +47.9] | +31.2 [+17.7, +44.8] | +31.2 [+17.9, +50.0] |
| Passage and neighbor | +31.2 [+14.6, +47.9] | +18.8 [+4.2, +35.4] | +25.0 [+14.6, +36.5] | +25.0 [+12.0, +41.7] |
| Version-filtered passages and neighbors | +18.8 [+6.2, +33.3] | +8.3 [+0.0, +20.8] | +13.5 [+5.2, +22.9] | +13.5 [+5.7, +22.9] |
| Filtering plus version inventory | +4.2 [+0.0, +10.4] | +0.0 [+0.0, +0.0] | +2.1 [+0.0, +5.2] | +2.1 [+0.0, +6.4] |

Question intervals keep both models together. The supplemental coarser intervals hold all questions about one product or statute together within domain. Both reflect this small, category-balanced study. [Authority definitions and sensitivity](authority-sensitivity/results.json)

| Cohort | Ordinary passages | Neighbors | Version filters | Plus inventory | Plus differences |
|---|---:|---:|---:|---:|---:|
| Software, smaller model | 10/24 | 12/24 | 15/24 | 18/24 | 18/24 |
| Software, larger model | 12/24 | 12/24 | 15/24 | 19/24 | 21/24 |
| Legal, smaller model | 8/24 | 11/24 | 14/24 | 16/24 | 16/24 |
| Legal, larger model | 12/24 | 13/24 | 15/24 | 17/24 | 17/24 |
| Questions asking about an explicit change | 4/16 | 2/16 | 10/16 | 10/16 | 10/16 |
| Questions asking when a change occurred | 8/16 | 7/16 | 8/16 | 8/16 | 10/16 |
| Version listing and inventory | 0/16 | 0/16 | 0/16 | 11/16 | 11/16 |
| Version-specific content | 10/16 | 12/16 | 14/16 | 14/16 | 14/16 |
| Ordinary content | 12/16 | 12/16 | 12/16 | 12/16 | 12/16 |
| Complex ordinary content | 8/16 | 15/16 | 15/16 | 15/16 | 15/16 |
| Publisher validated the original answer | 22/44 | 22/44 | 25/44 | 28/44 | 28/44 |
| Publisher did not audit the answer | 20/48 | 24/48 | 32/48 | 40/48 | 42/48 |
| Actual difference and inventory openings differed | 8/24 | 7/24 | 10/24 | 10/24 | 12/24 |

## A passage-first alternative

A separately frozen switch uses the ordinary flat search by default. It selects the source-backed list for seven questions. On four legal questions with two explicit, matched versions it can also open the paired differences. It treats the other 37 questions as ordinary flat searches. The following figures reuse the identical physical prompts and answers. The policy was frozen before native grades were opened, after earlier source-coverage results. Original per-question choices · [Secondary results](passage-first/results.json)

| Reader | Software | Legal | Pooled supported |
|---|---:|---:|---:|
| Ordinary 500-token passages | 22/48 | 20/48 | 42/96 |
| Flat default with listing inventory | 29/48 | 24/48 | 53/96 |
| Flat default with inventory and explicit two-version changes | 29/48 | 26/48 | 55/96 |

## Runtime and source reliability

| Domain and reader | Mean full provider tokens | Mean displayed source tokens | Median / 95th-percentile answer seconds |
|---|---:|---:|---:|
| Software, ordinary 500-token passages | 14,460 | 1,900 | 7.5 / 16.7 |
| Software, passage and neighbor | 14,461 | 1,899 | 6.6 / 16.9 |
| Software, version-filtered passages and neighbors | 14,399 | 1,846 | 6.5 / 16.9 |
| Software, filtering plus version inventory | 14,400 | 1,846 | 6.5 / 16.7 |
| Software, inventory plus paired differences | 14,404 | 1,846 | 6.6 / 16.7 |
| Legal, ordinary 500-token passages | 14,543 | 1,900 | 9.7 / 16.5 |
| Legal, passage and neighbor | 14,540 | 1,900 | 9.2 / 16.4 |
| Legal, version-filtered passages and neighbors | 14,541 | 1,900 | 9.3 / 16.7 |
| Legal, filtering plus version inventory | 14,543 | 1,900 | 9.8 / 16.7 |
| Legal, inventory plus paired differences | 14,556 | 1,900 | 9.2 / 16.7 |

Wall times include the provider calls and their in-command retries, on shared infrastructure. Separately indexing differences added 16,475 distinct legal embeddings (25.3 MB of vectors) and 3,349 software embeddings (5.1 MB). Incremental embedding time was 1,135 s for legal and 129 s for software in the measured builds. An inventory alone can be built from source-backed version metadata. Software time, tokens and quota checks · Legal time, tokens and quota checks

The publisher judged 22 sampled keys correct, one wrong and one ambiguous. Another 24 had no prior independent publisher judgment. A separate source-only audit of ordinary-neighbor and paired-difference responses on the two disputed questions identified six fully grounded replies across eight logical answers, versus four fully supported under reference-aware grading. The four Kubernetes replies cautiously identified the oldest sampled release and declined to claim a definitive historical first occurrence. Both source-only reviewers accepted all four. On the other question, a causal claim about dropout exceeded the cited source. [Two independent source-only ballots and official grades](disputed-source-audit/results.json)

A further audit verified consecutive version lineage. All 12 questions routed to differences showed at least one complete, genuinely changed before/after pair. One original legal version-list opening pooled different articles that shared a part number. A separate 69-question source-only check measures what preserving the full source name can fix. [Original Git identities and shown text](lineage-purity/readout.md) · [Independent scope study](inventory-scope/readout.md)
