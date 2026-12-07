# Finding the right filing and then finding the evidence inside it

The first comparison used keyword ranking (BM25) across **all 368 FinanceBench filenames**, 363 distinct PDFs and 53,803 physical pages. All six readers received the same searchable company names, reporting periods, forms and filenames. Each answer packet had a 900-token limit, including citations. The 150 released questions covered 40 issuers. [Sources](https://github.com/patronus-ai/financebench) · Frozen original and question selection

| Reader | First hit in the requested filing | Requested filing somewhere in the packet | All publisher-marked evidence pages in the packet |
|---|---:|---:|---:|
| 190-token passages | 24/150 | 46/150 | 18/150 |
| 190-token passages plus neighbors | 24/150 | 38/150 | 14/150 |
| 425-token passages | 28/150 | 39/150 | 14/150 |
| 425-token passages plus neighbors | 28/150 | 36/150 | 13/150 |
| 190-token passages restricted to the explicitly named issuer and report details | 33/150 | 74/150 | 22/150 |
| 190-token passages treating any single year as the report year | 83/150 | 109/150 | 33/150 |
| 190-token passages given the publisher's exact filing in advance | 150/150 | 150/150 | 48/150 |

Scoping by issuer and explicit filing details recovered all cited pages on four additional questions across two separate groups of issuers. That is 2.7 percentage points, below the five-point criterion. Simply restricting to the issuer gave the same 22 results. Most questions named an issuer; only two specifically requested a form. Even when the evaluator supplied the correct filing in advance, the 900-token reader missed at least one publisher-marked page on 102 of 150 questions. Finding the issuer or filing leaves substantial work to find the right evidence inside it. [Scored questions and costs](bm25-outcomes.json) · Scope activation

Treating a metric year as a filing year did especially well at recovering the publisher’s chosen filing. A later annual report can give just as complete an account of an earlier year. An independent audit found such alternatives in five of twelve hash-selected questions. In two cases the published answer itself misstated a magnitude or used an ambiguous fiscal label. Source-page recovery and reference-answer agreement both have limits as measures of truth. Independent source audit · [Twelve-question alternative-source comparison](acknowledged-alternatives/bm25.md)

This comparison covers the lexical part of normal hybrid search. The separately specified hybrid comparison adds local MiniLM vectors over every passage, including all competing filings. Both widths contain the full library, with 263,279 short and 129,047 longer passages. The fixed source criterion governs whether to run a two-model answer trial on the 30 questions reserved before scoring. [Search and promotion criteria](../../../demo/library_transfer/filing_scope/protocol.md)
