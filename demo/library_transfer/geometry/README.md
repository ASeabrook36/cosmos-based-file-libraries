# Where document structure has room to help

The source audit asks where a reader would have to look if it already knew exactly where the answer was. It counts all evidence needed for the answer, including the relevant header, exception, units, second event or second publication. A passage-sized result means an ideally placed 190-token slice can carry a complete known proof. A neighborhood-sized result allows up to 425 source tokens. Ordinary retrieval can already return several distant hits, so even a proof split between two files can be answered by a passage reader.

The two public title-free libraries contain 64 independently reviewed human questions. A complete known proof fits in 190 tokens on 43 of them. Ten more fit inside 425, ten use separated excerpts from the same document and one lacks a trustworthy complete source key. Across all 64, 83% had a known contiguous proof within 425 tokens. On the authors’ 36-question mixed library, 28 fit within 425, two need distant passages in one file and six deliberately ask about a pair of documents. These are opportunity estimates for an ideally placed window. Source census and family breakdown

In the independently replayed named-file interactive tests, 68 of 96 questions had a complete known proof inside 425 tokens. Against ordinary nearby reading on those 68, the smaller model gained seven fully supported answers and lost nine. The stronger model gained three and lost three. Only three of the 96 had known separated evidence. On those three the smaller model gained one and lost one, and the stronger model lost one. Seven had missing proofs, one had a dense proof wider than 425 and 17 had source or target problems. A positive result for cross-document linking on a deliberately two-document question set cannot predict the frequency of that need in a mixed library. Paired outcomes and uncertainty

The 36-question mixed library illustrates three practical cases. Emma’s account of matchmaking and Mr. Knightley’s objection fit together in 244 tokens. Explaining when Mr. Weston’s son took the name Churchill requires excerpts whose known proof spans 885 tokens. Comparing the treatment of unused annual leave and unused travel compensatory time draws on two federal fact sheets. A better local window could help with the first case. For the second and third, surfacing the second piece of evidence is the useful operation. [Original sources and questions](../fixture/README.md)

For scanned pages, physical association is a separate question. A value below a column header and a date next to a form label may be close in the OCR text. Reading order can still make their relationship ambiguous. Of 96 original question–page pairs, 18 ask for a table relationship, 25 a form field or correspondence metadata, eight list membership or order, 22 a heading, footer or page position, seven a graphic or diagram and 16 ordinary prose. A separate audit checked 26 original raster pages, including all source disagreements. Scan source audit

The existing project chunker provides a second way to check this interpretation. Of the 19 paired gains in complete source exposure from reducing its native target to 425 and keeping its immediate-neighbor policy, 17 were on questions for which a single well-placed 425-token window could already contain all the evidence. The eleven cross-document questions in that six-panel parameter comparison were all ties. Changing where ordinary passages begin or which passages rank first can matter even when no complex document relationship needs to be retrieved. [Production parameter results](../../../records/library-transfer-20261206/current-v1-size-study/readout.md)

## Interpreting the denominator

The primary panel includes 36 new questions from a researcher who read the documents and chose one cross-document question in each of six families. The 34-question authored title-free panel also contains purpose-written questions. The public named-file tasks have externally authored questions but each comes with a filename or title. The two standalone public samples retain independently judged, title-free, corpus-resolvable questions and omit 96 of 160 screened candidates. Five of 29 and two of 35 retained questions respectively target files previously present in the authored panel. The public panels were assembled for source diversity with deliberate domain quotas.

Hotpot selects two-document reasoning tasks by construction. The conversational panels deliberately include 40% partial or unanswerable turns. Their published targets originated with a model and were human-edited in many cases; the audit uses separate acceptance criteria and differentiates history from fresh external evidence. LongBench’s long-form questions have official choices without a complete original evidence key. Their geometry remains unknown here. These selection decisions prevent the pooled fraction across these libraries from estimating a particular customer's workload.

## Reproduction

Run the commands from the repository root with the project's Python environment. The local MT-RAG source SQLite file is required to replay exact original document offsets.

```sh
.venv/bin/python -m demo.library_transfer.geometry.census --database /private/tmp/library-public-bench/mt-full.sqlite
.venv/bin/python -m demo.library_transfer.geometry.scans
.venv/bin/python -m demo.library_transfer.geometry.short_proof propose --verify
.venv/bin/python -m demo.library_transfer.geometry.short_proof check --verify
.venv/bin/python -m demo.library_transfer.geometry.mt_proof propose --verify
.venv/bin/python -m demo.library_transfer.geometry.mt_proof check --verify
.venv/bin/python -m demo.library_transfer.geometry.finalize --database /private/tmp/library-public-bench/mt-full.sqlite
.venv/bin/python -m demo.library_transfer.geometry.join
.venv/bin/python -m demo.library_transfer.geometry.report
```

The join rechecks the locked source inputs and original native answer and blinded grade receipts for completed trials. The source intervals are upper bounds on the shortest possible proof. A newly found valid compact citation can shorten a bound. Wide or unknown cases may still have an undiscovered shorter answer. [Evidence rules](protocol.md) · [Independent short-proof procedure](short-proof-protocol.md) · [Paired comparison rules](outcome-protocol.md)
