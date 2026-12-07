# Do visible sections and reading costs help an agent retrieve all the evidence?

Showing section names and reading costs changed how the agent searched. It made nine fewer follow-up requests across 56 paired comparisons and used 9.7% fewer provider-reported tokens overall. It found every required source in one additional session. The test gives little evidence of a repeatable speed advantage for collecting complete evidence.

| Result | Flat passages | Same hits with sections and reading costs |
|---|---:|---:|
| All evidence, Reedmark Sound Collection | 23/32 | 22/32 |
| All evidence, Brindle Beck Quilt Circuit | 16/24 | 18/24 |
| All evidence across both libraries | 39/56 | 40/56 |
| All evidence when the opening was incomplete | 5/22 | 6/22 |
| Required facts with original source evidence delivered | 103/124 | 105/124 |
| Fully correct final answers | 39/56 | 40/56 |
| Fully correct answers with every required source delivered | 37/56 | 38/56 |
| Follow-up requests | 59 | 50 |
| Full-session provider input + output tokens, including the interrupted turn | 2,496,770 | 2,253,557 |

On 34 pairs the common opening supplied every required source before either agent made a decision. Of the other 22 pairs, both agents succeeded on three, only the flat agent succeeded on two, only the structured agent succeeded on three, and neither succeeded on fourteen. The observed gain was 1.8 percentage points. A descriptive 95% interval from resampling whole questions runs from −5.4 to +8.9 points. Model tier, retrieval budget and source libraries were held fixed.

Two independent source reviewers also checked the 18 required facts absent from the shared openings for equivalent ways to prove them. Both found the same additional acceptable passage. In the reticketing question, one sentence already establishes that March 17 belongs to the Harvest edition. Accepting that sentence alone raises the total to **41/56 flat and 42/56 structured**. Both additional successes in each arm occur at the common opening, so the three follow-up timing comparisons stay the same. Equivalent-source audit

For answer accuracy, two independent GPT-6.2-Sol reviewers saw the question, candidate answer and original-source facts, with condition, timing and tool traces hidden. They assessed 108 distinct answer texts, counting the interrupted run as an empty answer. A third review settled nine disagreements. Reedmark's fully correct answers were 25/32 flat and 23/32 structured. Brindle Beck's were 14/24 flat and 17/24 structured. The joint measure in the table requires both a fully correct answer and delivery of all frozen source evidence. It measures what the agent had available and how it answered. We did not grade inline citation formatting. Reedmark answer review · Brindle Beck answer review

### How long did complete evidence take?

The three pairs below are the only direct time comparisons in which both agents had to retrieve something and both succeeded. Times end when the final required line reached the agent. Tokens cover the model calls needed to request those lines.

| Question and repeat | Flat time | Structured time | Structured minus flat, tokens to request evidence |
|---|---:|---:|---:|
| Reedmark, ticket revisions and drawers (V10, repeat 2) | 18.14 s | 8.20 s | −22,970 |
| Brindle Beck, display kit revisions (L06, repeat 2) | 21.88 s | 15.53 s | −11,596 |
| Brindle Beck, short exhibition rail (L08, repeat 1) | 8.00 s | 24.12 s | +48,674 |

Across these three pairs, total time to receive the evidence was 48.01 s flat and 47.84 s structured. The structured agent used 141,585 tokens to request it, compared with 127,477 flat. Through the next model decision that processed the returned text, totals were 230,998 and 174,977 respectively. Counting every run, including failures, both arms had 35 complete sessions by 10 seconds and the structured arm led 39 to 37 by 20 seconds. Both had 35 complete sessions at a 30,000-token evidence-request budget.

### What accounted for the token difference?

Across the whole workload the flat agent requested 48 searches and 11 reads. The structured agent requested 36 searches and 14 reads. Neither requested an explicit outline. The structured opening was larger on every question, by a paired median of 79 tokens. Across all returned tool responses, the local tokenizer counted 22,615 tokens flat and 28,521 structured. The provider totals above include the model's runtime context and the cost of each extra decision. They count cached input once. On the median matched pair the structured agent used 60 more provider tokens. The aggregate saving came from larger differences in a smaller number of sessions.

Counting the actual prompt text supplied to the model, including the question, tool descriptions and repeated search history, gives **102,498 flat and 105,727 structured** across both panels. The structured text grew by 3.2%. The 9.7% aggregate saving applies to provider-reported usage for the complete set of sessions. Reedmark token ledger · Brindle Beck token ledger

One flat run on the longer library invoked a runtime discovery tool outside the experiment's three allowed actions. It received an empty resource list. We retained its delivered source evidence, recorded no answer, and kept the slot in every denominator. The full-session total includes the 37,115 provider tokens spent on the rejected turn. Counting only protocol-valid decisions gives 2,459,655 flat tokens and an 8.4% aggregate saving for structure. Removing that matched pair entirely leaves 39 versus 40 complete runs out of 55 and a 9.6% token saving. Time to complete evidence uses only actual, permitted source deliveries. Interruption receipt

## What the two agents saw

The local reader offers the same three actions in both conditions. An agent can search the whole file library or a narrower scope, inspect an outline, or read an original passage, section or document. A flat search response lists ranked passages and their handles. The structured response presents those same passages under their document and authored section path, with the estimated tokens to open each passage, section and document. Consecutive hits are grouped while global relevance order stays fixed. Both conditions return the same information for an explicit outline or read.

Each question starts with three original excerpts retrieved by a shared local BM25 index. Agents have up to three more tool requests. Source limits, returned IDs, available arguments, instructions, answer model and reasoning effort are identical. Only the search presentation changes. Both agents had the same action and source-token allowance. We measured the actual model tokens each consumed. The model could choose different later requests. Replay checks that an identical request in both conditions always delivers the same ranked original excerpts and that every counted line is present in the agent's view. Section labels, grouping and cost estimates are one combined intervention. The experiment does not isolate the individual contribution of each.

## What counts as finding the evidence?

The Reedmark Sound Collection contains eight unfamiliar manuals and registers with sixteen questions, including split evidence, competing editions and reused service codes. Its largest section fits in a single 420-token read. The independent Brindle Beck Quilt Circuit library contains nine files and twelve questions, including two handbooks of roughly 1,700 tokens each and sections that require more than one read. Both are authored benchmark collections. Each question has two independent pairs, for 56 paired comparisons in total. [Reedmark questions](../demo/structure_visibility/fixture/evaluation/questions.json) · [Brindle Beck questions](../demo/structure_visibility/long_fixture/evaluation/questions.json)

Independent authors wrote the files and fixed the questions, required facts and acceptable original source spans before seeing the search results. For each fact, the scorer checks whether all lines of at least one acceptable source combination reached the agent. It takes the union across turns. A question is complete when every required fact has its evidence. Navigation labels and references to unopened sources earn no retrieval credit. Factual answer quality is reviewed separately so, for example, retrieving a rule and its exception counts as successful retrieval even if the model applies the rule incorrectly.

Elapsed time starts when the local reader receives the question and ends when the last required original line arrives. This includes the agent decisions made to get there. A question complete on the automatic opening requires zero model tokens to *request* that evidence. Processing the opening and answering still uses tokens. The score includes both cumulative provider tokens spent requesting additional evidence and full-session provider input plus output. Cached input is included once and recorded separately. A local tokenizer also counts the text shown by the tools. All timed agents ran one at a time. Each question has two matched repeats, with the order of flat and structured sessions reversed. No grader ran alongside the timed sessions.

The controller uses independent ChatGPT-authenticated GPT-6-Luna calls for successive decisions and resubmits the exact accumulated history. This makes per-decision usage measurable. Persistent native clients may cache or bill that history differently. Time includes real model calls and local tools. The raw trace reports quota-meter checks separately. The comparison uses local retrieval and included Codex quota.

## Examples from the recorded searches

In the quilt library, the opening for a question about a shop's spring and autumn display showed two circulars. The structured result said that opening the entire August circular would cost 128 tokens and opening the March circular would cost 141. The structured agent opened both in each repeat and found the otherwise missing instruction to return the old cream cards in the addressed wallet. The flat agent had the same two document handles. It missed the return instruction once and needed a third follow-up the other time. [March circular](../demo/structure_visibility/long_fixture/corpus/window-kit-march.md) · [August change card](../demo/structure_visibility/long_fixture/corpus/window-kit-august.md)

One question asks where a carrying case with a missing buckle waits, who handles the repair, which docket to use, and what changes if the buckle turns up. The opening contains the waiting and cancellation rules and the code **C4**. The desk and docket live in a separate service directory. In the second repeat, the flat agent spent all three follow-ups searching inside the carrying-case manual. The structured agent read that manual, then searched the whole library and found **Oak Fitter, grey docket**. On another question using the same code for two different repairs, the flat agent found both directory entries and the structured agent missed one. The trace shows which searches worked and where the agents spent their limited turns. [Carrying-case manual](../demo/structure_visibility/fixture/corpus/carrier-manual.md) · [Service directory](../demo/structure_visibility/fixture/corpus/service-directory.md)

On only **3 of the 11 distinct questions** with an incomplete opening could a single default read of any passage, section or document in that opening have supplied the rest. For the other eight, a different search, a later page, or a combination of reads was necessary. I would keep the compact passage list as the default and test an action that follows an explicit source reference, such as “C4 in the case-repair directory,” directly to its matching entry with a citation. The choice of directory matters because the exchange directory also contains C4. This proposed action has yet to be tested in the paired comparison.

## Inspect or replay locally

Open either side-by-side viewer and select a question and repeat to see the exact excerpts, actions, timings and final answer. Reedmark traces · Brindle Beck traces

The repository environment is sufficient. From its root, these commands rebuild the search results and verify the recorded decisions, source coverage and scores. They make no new model calls.

```sh
.venv/bin/python demo/structure_visibility/run_trial.py replay
.venv/bin/python demo/structure_visibility/score_trial.py
.venv/bin/python demo/structure_visibility/run_long_trial.py replay
.venv/bin/python demo/structure_visibility/score_trial.py --long
.venv/bin/python demo/structure_visibility/audit_alternatives.py
.venv/bin/python demo/structure_visibility/review_answers.py
.venv/bin/python demo/structure_visibility/review_answers.py --long
```

To compare the two opening views directly, set `query` to a question and run the same search twice. This uses only the local reader.

```sh
query='The service directory has two M2 entries. Identify the receiving desk and transfer book for field correspondence and for listening-room host changes.'
corpus=demo/structure_visibility/fixture/corpus
.venv/bin/python demo/structure_visibility/reader.py "$corpus" "$query" --arm flat
.venv/bin/python demo/structure_visibility/reader.py "$corpus" "$query" --arm structure
```

[Matched primary protocol](../demo/structure_visibility/protocol.md) · [Long-document protocol](../demo/structure_visibility/long-protocol.md)

Both raw decision archives were restored in a clean temporary directory and reproduced their trial and answer-review records. Reedmark replay archive · Brindle Beck replay archive

The local repository suite passed all 2,762 tests, including 16 focused on this benchmark. Lint and the repository privacy check passed. All model sessions and answer reviews used included Codex quota. Azure spend was zero.
