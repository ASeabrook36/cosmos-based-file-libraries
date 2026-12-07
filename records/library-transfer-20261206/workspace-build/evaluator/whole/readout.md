# Whole-workspace search on two unseen mixed file libraries

At the primary 1,900-token allowance, short ordinary passages found every verified required original file on **157 of 208** questions. Adding original row or block context to 425-token hits reached 135. Adding a second index of source fields and their locations raised that figure to 146. The field index improved on the 425-token neighboring-passage result of 130 but lost 11 cases to short passage search, with zero wins unique to the field index. The difference versus the strongest ordinary control was −5.3 percentage points, with a 95% scenario-cluster interval of −12.0 to −1.8. The prespecified native-answer promotion gate failed. [Scoring receipts](summary.json) · [Preregistered comparison](../../../../../demo/library_transfer/workspace_build/protocol.md)

| Reader | 900 tokens | 1,900 tokens | 5,000 tokens |
|---|---:|---:|---:|
| 190-token passage | 146 | **157** | 176 |
| 190-token passage and neighbors | 138 | 153 | 166 |
| Whole file when affordable, 190-token fallback | 133 | 148 | 164 |
| 425-token passage | 129 | 144 | 159 |
| 425-token passage and neighbors | 107 | 130 | 154 |
| Whole file when affordable, 425-token fallback | 107 | 130 | 154 |
| 425-token hits with original row or block context | 113 | 135 | 173 |
| Row or block context plus source-field index | 142 | 146 | 166 |

**Both workspaces favor short passages at 1,900 tokens.** On the product team's 35 questions, ordinary passages found all required files 20 times and the field-index reader did so 19 times. On the backend team's 173 questions the counts were 137 and 127. We drew 10,000 paired bootstrap samples of the original source scenarios, stratified by persona, and reselected the best of the six ordinary readers inside each draw. The two personas have eight and nine independent held-out scenarios respectively. The 208 questions share those scenarios and the benchmark was constructed for workplace reasoning. These proportions are specific to this workload. [Source selection and independence](../../../worksurface-input/readout.md)

| How the publisher classifies the question | Questions | Short passages | Row or block context | Plus source-field index |
|---|---:|---:|---:|---:|
| Document only | 64 | 64 | 63 | 63 |
| Table only | 34 | 33 | 32 | 32 |
| Graph only | 25 | 2 | 1 | 1 |
| Multiple surfaces | 85 | 58 | 39 | 50 |

**What was actually found.** All 4,992 model-visible packets were independently reconstructed from their original-source ranges and matched their serving hashes. An original file counted only if the packet contained a range from that file. Validating every mapped graph path required its explicit publisher relation and all of its original file nodes. This checks which originals were represented. Returning those files does not demonstrate that their published dependency, a calculation, or a complete output was supported by the returned words. Seven graph questions include referenced artifacts absent from the declared input files. All seven stayed in the 208-question denominator. Seventy of the 85 multiple-surface questions require just one distinct original file as mapped by the published evidence. Looking up a table and a fact can be two operations on one file. Per-question results

**A stricter check on original text.** Three questions in three different scenarios had a substantive publisher answer string independently recoverable inside a substantive verbatim cited quote in the named original. Each qualifying answer also had to be absent from the question and the filename. At 1,900 tokens, short passages showed all three answers and the field-index reader showed two. The design intentionally excludes short numeric strings, multi-source calculations, generic booleans and strings found only in synthesized evaluator text. This denominator is too small for a general answer-accuracy estimate. No model answers were generated for this study.

**Why the different controls matter.** One genuine handoff question asked which of several workbooks contained the campaign-description field and how many records its worksheet held. At 1,900 tokens, short passages covered nine files and reached the required workbook. The field-index reader covered five and missed it. Success on file discovery alone still leaves the row-count operation to verify. On another question, which asked which file contained a remembered decimal value, the field-index reader retrieved the intended source where neighboring 425-token passages missed. The shorter passage reader recovered that source too. The index bought some gains over a long-window baseline while allocating too much of the same allowance to fewer files in other cases. Case receipts for pool_gt_0010 and pool_rg_0061

**Local resources.** Mean visible tokens were 1,899.8 for short passages versus 1,899.6 for the field-index reader. Median retrieval and rendering plus query encoding took 28.3 versus 35.2 milliseconds, and the 95th percentiles were 52.4 versus 99.8 milliseconds. The richer reader recorded a structural action or attempt on 204/208 questions. Timings reflect this local host. The study does not measure service network latency, downstream answer tokens, or Cosmos request charges. [Per-arm timing, events and per-format breakdown](summary.json)

The release verified both complete publisher commitments before emitting only ID and question to the retriever. Source safety excluded zero questions. An initial evaluator mistakenly interpreted a graph relation as a filename. Its immutable source and receipts were preserved. The corrected scorer verifies each alternating node–relation–node triple against the pinned graph before mapping its file nodes. Both versions used the same frozen search packets. [Initial diagnostic](../first-pass-graph-label-as-name/summary.json) · [Corrected evaluator](../../../../../demo/library_transfer/workspace_build/evaluate.py)
