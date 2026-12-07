# Including a referenced entry in a search hit

**On these two libraries, inline entries improved complete retrieval and reduced overall calls, time and model tokens. The savings came from the questions that required a second source.** All comparisons below are between two agents with the same four tools. The first number is on-demand `follow_reference` and the second is the inline reader.

| Result | Paper theatre, 32 runs per reader | Walking atlas, 32 runs per reader | Combined, 64 runs per reader |
|---|---:|---:|---:|
| Complete source evidence | 30 → 32 | 26 → 32 | 56 → 64 |
| Fully correct answer with all source evidence delivered | 29 → 32 | 23 → 32 | 52 → 64 |
| Had all evidence at the opening | 30 → 32 | 8 → 28 | 38 → 60 |
| Agent-issued follow-up requests | 9 → 10 | 25 → 9 | 34 → 19 |
| Model decisions, including final answers | 41 → 42 | 57 → 41 | 98 → 83 |
| Total elapsed seconds through final response | 236.85 → 226.39 | 379.73 → 257.27 | 616.57 → 483.66 |
| Full-session provider tokens | 574,788 → 537,464 | 870,680 → 562,889 | 1,445,468 → 1,100,353 |

Across 32 distinct questions, two repeats produced 64 paired comparisons. Both arms retrieved all evidence in 56 pairs. Inline recovered the remaining eight. Requiring each applicable original sentence linking the procedure to its directory gave the same counts. The inline reader delivered 108 of 108 individual required facts, compared with 98 of 108 on demand. Within 10 seconds and 30,000 model tokens to request the evidence, the counts were 63/64 inline and 51/64 on demand. Paper-theatre source scores · Walking-atlas source scores

Two independent GPT-6.2-Sol reviewers graded final answers with condition, timing and trace hidden. A third review resolved three disagreements among 123 distinct answer texts. On demand, 52/64 answers were fully correct, all with the complete underlying evidence. Inline reached 64/64 on both measures. Among the 48 runs per arm whose question specifically required facts from a directory entry, the answer included the correct target document and lines for every such fact in 40/48 on demand and 48/48 inline. That check counts citations anywhere in the answer. Paper-theatre answer review · Walking-atlas answer review · Target citation audit

### Where the time and tokens went

For the walking atlas, full-session median time fell from **11.76 to 6.81 seconds**. Across all pairs in both libraries, aggregate elapsed time fell 21.6% and provider tokens fell 23.9%. In the 18 pairs where the ordinary opening was insufficient and both readers eventually obtained everything, time to receive the final source averaged **9.22 seconds on demand and 1.70 seconds inline**. Inline was faster in 16 of the 18. Model tokens spent to request the complete evidence totaled 423,459 versus 79,666. Including the next model turn that processed it gives 630,894 versus 321,442. The paper-theatre panel had no pairs meeting this harder timing criterion. Source-chain and MCP replay on the walking atlas

The tool responses themselves grew from 17,776 to 19,895 locally counted tokens. Across all model decisions, the literal submitted prompts, including repeated history, fell from 86,252 to 76,001. The paired median difference in full-session provider tokens was only six tokens in inline's favor, even though aggregate usage fell substantially. Avoiding an extra model turn on a subset of questions accounts for much of the saving. On the paper-theatre panel, which had almost everything in the ordinary opening, inline made one additional call and the median paired difference in session duration was 0.013 seconds slower.

Separating questions by their ordinary opening makes the trade-off visible. For the **26 pairs missing evidence at the opening**, inline reduced follow-ups from **25 to 5**, full-session tokens from 780,073 to 425,574, and elapsed time from 341.47 to 204.01 seconds. On the **38 already-complete pairs**, follow-ups rose from 9 to 14, tokens from 665,395 to 674,779, and elapsed time from 275.10 to 279.64 seconds. These groups use the benchmark's answer key, which a live system would not have. Among the 52 pairs in which both agents returned a fully correct, supported answer, the totals still fell from 492.77 to 400.79 seconds and from 1,180,808 to 950,307 tokens. [Combined paired comparison](../records/local-inline-reference-comparison-20261204.json)

One on-demand paper-theatre run attempted a runtime discovery operation outside the four allowed tools. It received an empty resource list. The run retains its previously delivered evidence, actual time and tokens, and an empty final answer. Removing the entire matched pair leaves 1,398,732 versus 1,077,369 provider tokens and 601.00 versus 472.32 elapsed seconds, still about 23% fewer tokens and 21% less time. The walking-atlas runs all completed normally.

### What was actually attached

The undated Tarn Loop invitation and its reply both use K4. The Copy Bench entry tells Em to wrap the outgoing invitation in onionskin with blue chevrons facing out. The Calendar Office entry tells her to fasten a round zinc token to the upper-right corner of the reply. The inline reader put each entry beside its own reference and delivered the separate rule to keep both papers under one case number. It answered with zero follow-ups in both repeats. On demand, the agent used two follow-ups both times and still missed the reply instruction in the second repeat. In the first repeat the two full answers took 5.83 seconds and 11,523 provider tokens inline versus 20.61 seconds and 57,962 tokens on demand. Inspect the Tarn Loop pair · [Original dispatch book](../demo/inline_reference/transfer/corpus/dispatch_book.md)

Across the 64 inline sessions, 38 directory entries were attached. All matched the author's original reference and target lines and all appeared during the opening search. Twenty-eight supplied a missing requested fact. Ten were correctly resolved references that were incidental to the question. For example, a question about where to stand an advert already had its answer in the ordinary hits, and the inline reader also showed an unneeded filing entry. The independent replay checked all 181 observed tool responses through MCP, including the results of ordinary search and explicit follow, the displayed text and the underlying source spans. Paper-theatre attachment audit · Walking-atlas attachment audit

The guard skips ambiguous and withdrawn codes and leaves long entries to explicit follow. It also made one overly conservative choice. The Mallow Arch instruction names one genuine P8 entry but uses the phrase “current survey list” elsewhere in the hit. The reader treated “list” as a possible second directory and skipped the attachment. Manual follow remained available. This behavior is included in the comparison. [Walking-atlas files](../demo/inline_reference/transfer/corpus)

## What the local MCP reader does

Both readers expose `search`, `outline`, `read` and `follow_reference`. Both start with the same three ranked passages, original file and line citations, section paths and reading costs. When a search hit unambiguously points to a directory entry, the inline reader places the entry immediately below the referring passage. It labels the connection and cites the destination's original file and lines. An agent can still follow a longer reference, choose between two printed references, or run another search.

The reader follows one hop. A complete target must fit within 140 source tokens, including its source headings. A search can add at most 240 source tokens across the three hits, in relevance order. It omits material already delivered and skips an entry whose substantive text is already in the search results. Citations and formatting also use context and are included in the measurements. These caps limit added text per search. The same tools, three optional model-issued requests and 420-token explicit read/follow limit apply in both conditions. [Reader implementation](../demo/inline_reference/reader.py)

From the repository root, start the local MCP server with either presentation.

```sh
.venv/bin/python -m demo.inline_reference demo/inline_reference/fixture/corpus --arm inline
.venv/bin/python -m demo.inline_reference demo/inline_reference/fixture/corpus --arm follow
```

Run one command per MCP server. An external MCP client can launch the checkout's `.venv/bin/python` with the absolute path to `demo/inline_reference/__main__.py`, the absolute corpus path and the desired arm. The server communicates over standard input and output. [MCP entry point](../demo/inline_reference/__main__.py)

## What the comparison measures

Two authors independently wrote fresh source files, questions, reference annotations and supporting source coordinates. The reader developer used separate files. Before timing either panel we froze its corpus, both opening views, prompts and counterbalanced schedule. Two fresh agents answered each question per condition, with presentation order reversed on the second repeat. They used the same ChatGPT-authenticated GPT-6-Luna model at medium reasoning effort and ran one at a time. Local retrieval used the existing structured BM25 reader. All model calls used included Codex quota. Azure spend was zero.

The first library uses 14 documents about a paper-theatre lending exchange. Its ordinary opening hits already held all requested facts on 15 of 16 questions. We kept all of them and commissioned a second test before reviewing any comparative outcomes. That library has 12 documents about a civic walking-atlas cooperative. A user describes an incident and a procedure connects it to a remedy filed under a directory code and described in different words. The ordinary opening had all the evidence on four of its 16 questions, increasing to 14 with inline entries. The two panels have separate frozen sources and schedules. [Primary protocol](../demo/inline_reference/protocol.md) · [Transfer protocol](../demo/inline_reference/transfer_protocol.md)

The evidence score requires delivery of the actual original lines for every requested fact. An independent audit checks the source-to-entry connection and the full source chain. Four primary answer-key quotes are excerpts within their registered original lines. Scoring verifies the excerpt and still requires the full original line, at the same coordinates. Blinded reviewers grade final answers independently of which sources were delivered. The joint measure requires both a fully correct answer and complete source evidence. It measures what the agent saw and said, without grading the punctuation or placement of its citations.

Elapsed time includes local retrieval and model decisions, excluding quota checks. Full-session measures end when the agent finishes its answer. Time to complete evidence ends at the delivery of the last required source line. An automatic opening issued by the controller needs zero model tokens to request. Reading that text and answering use tokens and are included in full-session figures. Provider totals count cached input once. We also count the tool responses and the literal prompt text, including repeated history, with a local tokenizer. The timed loop used in-process tools. A separate replay checks its model-visible content through the public MCP stdio server. These results reflect these document types, model tier and local reader. Cosmos service latency and request units were outside this experiment.

## Replay locally

The viewers show the exact text and line citations the model saw, every action it requested and the answer reviewers graded. Paper-theatre traces · Walking-atlas traces · [Combined comparison](../records/local-inline-reference-comparison-20261204.json)

From the checkout root, these commands validate public records without making new model calls.

```sh
.venv/bin/python -m demo.inline_reference.run_trial replay --archive output/inline-reference-replay.zip
.venv/bin/python -m demo.inline_reference.transfer_trial replay --archive output/inline-reference-transfer-replay.zip
.venv/bin/python -m demo.inline_reference.assess score
.venv/bin/python -m demo.inline_reference.assess score --transfer
.venv/bin/python -m demo.inline_reference.assess answers
.venv/bin/python -m demo.inline_reference.assess answers --transfer
.venv/bin/python -m demo.inline_reference.summary
.venv/bin/python -m demo.inline_reference.audit
.venv/bin/python -m demo.inline_reference.audit --transfer
.venv/bin/python -m demo.inline_reference.citation_audit
```

The full local suite passed all 2,804 tests present at collection. A final focused run passed all 32 inline-reference tests, including two citation-format cases added during the full run. Lint, the repository privacy check, both raw decision archives and both sets of original grading receipts passed verification. Paper-theatre raw decisions · Walking-atlas raw decisions
