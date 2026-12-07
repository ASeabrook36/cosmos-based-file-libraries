# Does following a reference help when directories reuse a code?

**Yes for complete evidence. The new action cost more model tokens, and the few directly comparable successes took slightly longer.** In 28 paired comparisons, the current reader reached every required source in 12 runs (43%) and the reader with `follow_reference` did so in 22 (79%). The opening already contained all evidence in 10 pairs. Among the remaining 18 pairs, the new tool raised successful retrieval from **2 to 12**. Compare the actual agent traces

| Measure | Current reader | With `follow_reference` |
|---|---:|---:|
| Every required source reached | 12/28 | 22/28 |
| Every required source when the opening was incomplete | 2/18 | 12/18 |
| Individual facts with their evidence delivered | 44/62 | 56/62 |
| Fully correct answers with every required source delivered | 11/28 | 21/28 |
| Complete evidence within both 10 seconds and 30,000 model tokens to request it | 12/28 | 20/28 |
| Follow-up actions | 9 | 19 |
| Whole-session model tokens, including answers | 471,416 | 754,626 |
| Median time to finish a session, including answers | 7.00 s | 11.88 s |

Across all pairs, both agents succeeded in 12, only the follow-enabled agent succeeded in 10, and neither succeeded in six. The difference was **35.7 percentage points**. A descriptive 95% bootstrap interval, resampling the 14 questions together with their two repeats, ranges from +14.3 to +57.1 points. A separate, stricter check also required delivery of the original sentence connecting each procedure to its directory. It produced the same 12 and 22 complete runs. Both available entries and their connecting sentences must be seen on a two-reference question. Paired source scores · Original reference and source-chain audit

Two independent GPT-6.2-Sol factual reviewers saw the questions, answers and source facts with the condition and trace hidden. A third reviewer resolved one disagreement among 56 answers. All 11 current-reader answers and all 21 follow-enabled answers that passed the full rubric also had complete source evidence. The rubric required some background details beyond the literal question. One follow-enabled answer correctly gave the rule for January 9 and both service steps but omitted its January 6 effective date. One current-reader answer correctly gave the withdrawal and referral but omitted that the old job slip still named the entry. Blinded answer grades

### Time and tokens

Only two pairs needed another source and succeeded in both conditions. Each required one extra action in either reader. Time to reach all the evidence averaged **6.33 seconds current and 6.98 seconds with follow**. Across the two pairs combined, the agents spent 35,694 and 45,917 model tokens respectively to request that evidence. The follow-enabled agent took longer on both pairs and used fewer tokens on one. Two matched successes give limited evidence about speed on questions both readers can solve.

Over all 28 sessions per condition, the extra 10 successful retrievals came with **60.1% more total provider tokens** and 28.5% more total elapsed time. Median within-pair changes were +11,609 provider tokens and +1.51 seconds. On 10 of 18 runs with an incomplete opening the current agent answered without attempting another action. The follow-enabled agent did that on four. The current reader made 37 model decisions and the new reader made 47. Their original tool responses used 10,294 versus 9,789 locally measured tokens across the whole workload. Their submitted prompts, including repeated history, used 31,864 versus 45,394. Cached input accounted for 251,136 versus 407,040 provider tokens.

### What a source-scoped lookup changed

Three questions needed a different answer for **K2**. Both repeats of each question succeeded only when the tool was available.

| Question | Directory named by the source | What its K2 entry actually instructs |
|---|---|---|
| Catching shutter (F04) | Field Service | Fit the short pivot pin and check travel with the blue gauge. |
| Loose sounding weight (F08) | Instrument Bench | Dress the burr on the clevis and fit a fresh split ring. |
| Broken screen straps (F09) | Cloth Bench | Sew a webbing bridge over each original buckle and keep the old straps. |

The current reader frequently named the right directory and code, then stopped before reading the entry. In the audited trajectories, neither agent received a competing same-code entry's body for the relevant route. The measured gain came from opening the missing correct entry. [Field Service](../demo/reference_follow/fixture/corpus/field-service.md) · [Instrument Bench](../demo/reference_follow/fixture/corpus/instrument-bench.md) · [Cloth Bench](../demo/reference_follow/fixture/corpus/cloth-bench.md)

The tool still depends on the agent choosing to use it. On the handbell question (F10), the follow-enabled agent opened Instrument Bench P3 and explained how to steady the clapper. Both times it stopped before opening Loan Counter G8 to identify who could collect the bell. On another question both agents named the handover route and left the procedure itself unread in both repeats. These are concrete cases for testing whether the agent recognizes every outstanding reference in a multi-part question.

## How the tool works

A search hit can contain an instruction such as “use P3 in the Casework Directory.” The agent can give that hit's passage ID or its original filename and line range to `follow_reference`. The reader checks that this session has seen the source, takes the directory and code from the source, and finds the entry within that directory. The response gives the original text with its filename and lines. If a passage names multiple routes, the agent can specify which printed code or directory it means. Reading or searching the full library stays available.

The local index keeps each directory's identity with each entry code. This matters for the test library, where P3, G8 and K2 each occur in six directories. A lookup in the wrong directory might yield a plausible instruction for the wrong job. A missing or ambiguous target returns no original evidence. The agent reads the policy that names the route to determine the governing edition and applicable exceptions.

## Local MCP demo

From the checkout root, serve the included library over MCP stdio. Pass another Markdown corpus directory to run it over those files. `--arm current` serves the comparison reader. The default includes the new action.

```sh
.venv/bin/python -m demo.reference_follow demo/reference_follow/fixture/corpus
```

For an MCP host running in another directory, set its command to the absolute path of the checkout's `.venv/bin/python`. Its two arguments are the absolute path of `demo/reference_follow/__main__.py` and the absolute path of the corpus directory. Each stdio process serves one library and keeps the set of previously delivered sources local to its session.

A client calls `search`, then uses `follow_reference` with the visible passage ID or original citation containing the route. For example, after retrieving the reference on line 9 of the quayside intake manual it can issue the following request.

```json
{"name":"follow_reference","arguments":{"id":"quayside-intake.md:L9"}}
```

That call opens the P3 entry printed in the Casework Directory, which says to rest the damp chest on two cork runners and keep its brass vents open until the blotter stays white. The sign-off required before treatment comes from the intake manual. [Quayside intake](../demo/reference_follow/fixture/corpus/quayside-intake.md) · [Casework Directory](../demo/reference_follow/fixture/corpus/casework.md)

The earlier Reedmark example stores several directories as subsections of one file and writes entries as sentences. The public CLI also recognizes this layout. Following the carrying-case manual's “C4 in the case-repair directory” opens the **Case repairs** heading and the line that names the **Oak Fitter and grey docket**. The exchange section's C4 names a different desk and docket. This compatibility extension is checked separately from the frozen reader used for timing. [Original carrying-case rule](../demo/structure_visibility/fixture/corpus/carrier-manual.md) · [Original service directory](../demo/structure_visibility/fixture/corpus/service-directory.md)

On fresh MCP sessions, all 14 valid authored references resolved to the specified entry. The fifteenth named a withdrawn R9 and returned no entry, although five other directories did contain R9. All 15 attempts to substitute another directory using the same code returned no source evidence. All 15 attempts to follow a citation the session had never received were rejected. Every one of the 84 actual tool requests from the timed trials also replayed with identical visible text, source spans, hits and error handling through both the frozen and public MCP server. In the live agent sessions, 15 of 17 follow requests returned the intended entry, one recognized the withdrawal and one rejected a document handle that did not identify the passage. Public MCP replay and collision checks

## What was measured

An independent author froze 13 new source files, 14 questions and the 31 required facts before seeing any retrieval outcomes. Eight questions combine a local rule with a single reference. Two use multiple references, one tests a revision, two are direct controls, and one names a withdrawn entry. An independent developer built the lookup using different files. The original structured reader reproduced the exact same three opening hits, contents, titles, section names, costs and handles in both conditions. Both agents had the same search, outline, read, instructions and three optional follow-ups. Each tool action could return up to the applicable standard source limit. A follow and a normal read had the same 420-source-token cap. The extra tool's description was shown only where it was available and counts toward context use. [Protocol](../demo/reference_follow/protocol.md) · [Questions](../demo/reference_follow/fixture/evaluation/questions.json) · [Original evidence key](../demo/reference_follow/fixture/evaluation/gold.json)

GPT-6-Luna at medium reasoning effort answered each question twice in each condition. Sessions ran serially with order reversed on the second repeat. Each model decision received the exact prior tool and action history. The score checks original text, filename, lines and revision hash for each required fact. A matching code from another directory cannot earn credit. Time runs from the opening query until the final required original source line arrives, including model decisions and local retrieval. Quota checks are excluded. Whole-session figures include reading the last evidence and writing the answer. Provider tokens count input plus output with cached input counted once. Prompt-only and tool-text measurements use the same local tokenizer throughout. Prompt-only totals count the literal question, advertised tools and accumulated action history sent to each decision. The CLI passes the output schema separately. The timed loop called the local reader directly. The independent MCP check replays its returned text and source spans over stdio. These measurements apply to this deliberately collision-heavy library and model, with no Cosmos latency or request-unit charges.

## Reproduce the results

From the checkout root, the following commands rebuild the local reader and verify the recorded model decisions and scores. The replay and scoring commands make no new model calls.

```sh
.venv/bin/python -m demo.reference_follow.run_trial replay --archive output/reference-follow-replay.zip
.venv/bin/python -m demo.reference_follow.evaluate score
.venv/bin/python -m demo.reference_follow.evaluate answers
.venv/bin/python -m demo.reference_follow.check_mcp
.venv/bin/python -m demo.reference_follow.check_mcp --module demo.reference_follow
.venv/bin/python -m demo.reference_follow.show_pairs
```

All 2,774 local repository tests passed, including 12 focused tests for this tool, its compatibility behavior and the trial runner. Lint and the repository privacy check passed. All 56 timed sessions completed on included Codex quota with no retries or rejected model turns. Azure spend was zero. Raw decision replay
