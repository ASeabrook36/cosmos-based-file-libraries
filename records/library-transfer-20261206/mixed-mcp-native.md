# Can models use the shorter source interface?

Sixteen held-out questions used sixteen named original documents. Four concerned Social Security, four Veterans Affairs, four company privacy policies and four nondisclosure agreements. Both models received the same active source authorized by the publisher. The government cases used original HTML. The others used the released source reading copies. The two model tiers were `gpt-6-luna` and `gpt-6.2-sol`.

Each interactive reader began with the same original evidence, up to 440 source tokens. The previously verified shorter interface let the agent select a session reference. The detailed interface required its original arguments. Each allowed two attempts and at most 380 original tokens per read. A single ordinary response could spend up to 1,200 tokens on passages and adjacent text. The registered sample preceded any model answers. A fully supported answer had to answer all required facts correctly and cite delivered original evidence for its claims. Two blind reviewers graded each distinct answer/evidence pair. A third adjudicated 9 of 96 pairs.

| Model and interface | Supported / 16 | Correct / 16 | Mean original tokens | Mean visible transcript¹ | Mean gross / uncached input | Mean output | Median native seconds | Failed attempts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna · detailed | 9 | 13 | 435.12 | 2327.31 | 28065.06 / 6505.06 | 227.62 | 101.95 | 7 |
| Luna · compact | 8 | 12 | 547.88 | 991.62 | 30559.12 / 6655.12 | 227.44 | 151.54 | 0 |
| Luna · nearby | 13 | 15 | 1097 | 1232.25 | 12485.06 / 3813.06 | 167.25 | 174.54 | 0 |
| Sol · detailed | 12 | 13 | 595.81 | 2816.44 | 48360.19 / 8000.19 | 393 | 25.51 | 8 |
| Sol · compact | 12 | 13 | 645.5 | 1130.81 | 41806.06 / 7934.06 | 308.19 | 21.23 | 0 |
| Sol · nearby | 13 | 14 | 1097 | 1232.25 | 20181.12 / 3149.12 | 308.25 | 17.34 | 0 |

¹ Actual model prompt, visible tool replies, issued argument text, and one copy of the tool schemas and initialization instructions. Provider counts also include native model runtime context. The JSON includes a 16-question amortization of first-use instructions and measured wire costs. Setup entries cover observed request/reply pairs. One-way MCP notifications carry no source or model response.

Compared with detailed, the compact reader had 4 paired gains and 5 losses across 32 model-question cases. The change was -3.12 percentage points (95% source-cluster bootstrap -21.88 to +15.62).

Compared with nearby, the compact reader had 3 paired gains and 9 losses across 32 model-question cases. The change was -18.75 percentage points (95% source-cluster bootstrap -40.62 to +0.00).

| Source family | Question-model pairs | Ordinary nearby | Detailed | Compact |
| --- | ---: | ---: | ---: | ---: |
| Nondisclosure agreements | 8 | 7 | 5 | 5 |
| Company privacy policies | 8 | 5 | 4 | 3 |
| Social Security | 8 | 7 | 7 | 5 |
| Veterans Affairs | 8 | 7 | 5 | 7 |

Each family has four independent files, with two model answers per file.

The matched-action gate rejected 15 detailed calls. Direct replay against the actual original-file API showed that 7 were genuine failures, all on Luna. Six used a different document address and one had a stale revision. The other 8, all on Sol, requested a valid alternative line within the advertised region. All eight returned evidence different from the offered fixed-anchor read. The compact interface made zero invalid attempts. The native comparison measures both models on the same fixed source locations. The detailed product also supports these additional line choices. Real original-file replay of all rejected requests

A separately locked sensitivity graded the first completed ordinary answer even when the model tested an empty inventory. This replaced 4 answers. The initial ordinary replies were fully supported on 13/16 Luna questions and 13/16 Sol questions. The compact reader had 3 gains and 9 losses against this first-answer comparison. [First completed-answer sensitivity](mixed-mcp-first/outcomes.json)

| Model and interface | Questions with no successful read | Successful actions | Tool errors |
| --- | ---: | --- | ---: |
| Luna · compact | 7 | nearby 8, HTML prose 3, option page 1 | 0 |
| Luna · detailed | 14 | HTML prose 2 | 7 |
| Sol · compact | 5 | nearby 16, HTML prose 3, option page 2 | 0 |
| Sol · detailed | 5 | nearby 13, HTML prose 1 | 8 |

14 completed native answers probed an empty tool inventory across 4 ordinary-control episodes. The source-only protocol retained the originals, then requested the unchanged input again. The preceding table reports accepted answers. Charging every rejected completed answer gives these resource totals per original question.

| Model and affected interface | Mean gross / uncached input | Mean output | Median elapsed seconds including exclusions |
| --- | ---: | ---: | ---: |
| Sol · nearby | 69,692 / 7,604 | 759 | 18.2 |

For rejected turns, elapsed time is estimated from creation to final write of each original event log. Provider token counts came from the completed-turn usage records.

Installing these 16 files together took 413.54 seconds locally with an empty embedding cache and 1.63 seconds with the existing cache. The source-endpoint scoring index added 36.49 seconds at cold install and 1,105,920 dense-vector bytes. The two tool presentations share the same stored index. These one-machine installation measurements are separate from the model episode times.

11 native answer episodes required a retry. 41 attempts recorded a provider rate-limit response. The table includes retry time. The underlying records also give completed-attempt time. Each isolated interactive episode installed its single allowed file from a warm local vector cache on its first actual read.

Eight questions initially offered a second page of options. Agents opened 3 option pages. All 16 questions had at least one available source read. Original and compact reads were verified against the same source material for each file before the native trial. The independent dataset audit covered three selected questions and judged those three valid. A separate source-key review by a study author, before the complete answers and scores existed, judged seven more keys valid, four partial and two unresolved. For example, one published reply to a request for a benefit calculation supplies only the first input. All sixteen counted in the primary result.

On the ten responsive source keys, Luna had 10/10, 6/10 and 5/10 fully supported answers for ordinary nearby, detailed and compact respectively. Sol had 8/10, 8/10 and 8/10. This is a source-validity sensitivity within the same files.

[Scores and per-case native usage](mixed-mcp-native/outcomes.json) · Actual transcript and navigation measurements · Measured 16-file installation · Study-author source-key review · Frozen cases and source identities · Exact controls and audit intersection
