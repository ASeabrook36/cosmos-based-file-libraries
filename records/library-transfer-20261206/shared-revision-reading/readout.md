# Read repeated wording once while preserving the revision it belongs to

When ordinary search returns the same paragraph from two editions, the library can show the wording once. At its second location the reader sees a short pointer beside that edition’s own citation. A changed word, date or exception stays visible in its original location. The connector proposes repeated spans from short word fingerprints, verifies each match against the original characters, and can expand every pointer on demand. Both copies must already be in the returned evidence. [Reader and controls](../../../demo/library_transfer/shared_passages/reader_protocol.md)

| Fresh published VersionQA questions | Ordinary source tokens | Same evidence with pointers | Questions saving at least 5% | Additional source characters when the saved space was refilled |
|---|---:|---:|---:|---:|
| 24 legal-revision questions | 1,900 | 1,482 | 22/24 | 1,780 |
| 24 software-revision questions | 1,900 | 1,521 | 19/24 | 2,443 |

**The smaller response saved 21.0% of the text sent as evidence.** The mean fell from 1,900 to 1,502 source tokens. A separate replay reopened original revisions and checked all 240 question-by-presentation packets, including the controls. All compact packets expanded to their original wording. These numbers measure the evidence supplied to the model. The separate two-model trial evaluates complete, correctly cited answers, provider tokens and elapsed time. [Per-question measurements](source-results.json) · Original-source replay · Frozen model comparison

Finding repetitions inside the returned excerpts took about 2.6–2.7 ms at the median and saved about as many tokens as preparing fingerprints during ingestion. The prepared lookup took about 1.4–1.5 ms. It added 3.5 MB and 6.9 seconds to build for the legal library, and 3.8 MB and 6.4 seconds for software. At the observed mean lookup savings, that preparation would recover its local build time after about 3,844 or 5,656 queries per complete library revision, respectively. Looking for repetition at response time is the simpler implementation for a lightly queried library. [Measured build and lookup costs](source-results.json) · Break-even calculation

The qualifying pattern was scarce in the five other libraries we checked. Only 9 of 448 ordinary questions had enough long, repeated passages in the returned evidence to save even 5% before charging for pointers. Revision comparisons concentrate the same wording from separate files in one response. [Seven-library opportunity check](../shared-passages/readout.md)
