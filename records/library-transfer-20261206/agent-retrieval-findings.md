# What changes when the agent can search again

**Following a document title to its source improved one-shot answers to questions about two articles. When agents could search again, much of the advantage shifted to token use.** The experiment used two disjoint libraries of 480 short Wikipedia articles each. Each library had 48 independently published HotpotQA questions. GPT-6-Luna and GPT-6.2-Sol both answered every question. A fully supported answer had to give the correct result and cite visible source text establishing it. Full model tokens are the provider’s recorded input plus output, including cached input.

## How the reader works

At ingestion, the reader makes a directory of article titles. When a passage mentions a title that identifies just one other file, it stores the exact source location and the destination. Search can then return the passage making the reference **and** relevant original text from the destination. The direct-title comparison uses titles that appear in the question. All readers also have ordinary passage retrieval available. [Reader implementation](../../demo/library_transfer/title_links/reader.py)

| Reader | One opening, both libraries, fully supported /192 | Up to two follow-ups, library B, fully supported /96 | Follow-up calls in B | Mean full model tokens in B | Median agent seconds in B |
|---|---:|---:|---:|---:|---:|
| Passages | 97 | 70 | 51 | 27,920 | 50.5 |
| Passages and neighbors | 103 | 75 | 51 | 28,500 | 45.5 |
| Direct title lookup | 134 | 78 | 33 | 23,913 | 47.6 |
| Direct titles and links in the text | **153** | **79** | **31** | **22,695** | 47.7 |

With one 900-token opening, links beat direct titles by 9.9 percentage points, with a paired 95% interval of 2.1 to 17.7. The benefit depended on the question. It was +28.1 points when the reader had to discover the second subject and −8.3 points on direct comparisons. Both model tiers improved against direct titles overall. At roughly 13,350 full tokens and 41 seconds per one-shot answer, agent cost was similar across these readers. Paired one-shot results

With follow-ups, the neighbor reader began with every publisher-designated supporting line in 68 of 96 cases and found them in 89 after its extra searches. The linked reader started at 88 and finished at 93. Compared with neighbors, links gave four additional fully supported answers, a 4.2-point difference with a paired interval of −2.1 to 10.4. Compared with direct titles, the difference was one answer, with an interval of −4.2 to 6.3 points. The smaller model accounted for the improvement over neighbors, scoring 35/48 versus 30/48. The larger model scored 44/48 versus 45/48. [Native comparisons](interactive-hotpot-b/paired-source-groups.json) · Source coverage

The linked reader used **20.4% fewer full model tokens than neighbors**. The paired interval was 10.2% to 30.3% fewer. Uncached input fell 17.5%. On this shared host, the interval for mean agent time ranged from 8.0% faster to 11.6% slower. Building the source links added 338 local embeddings and 6.9 seconds to a 59.1-second cold index build. Across 288 repeated warm searches per reader, median source lookup took 9.7 ms with links and 8.7 ms with neighbors. These are local measurements. Production Cosmos throughput and charges require a separate measurement. [Model costs](interactive-hotpot-b/paired-resource-costs.json) · [Warm lookup](interactive-hotpot-b/warm-timings.json) · [Index build](interactive-hotpot-b/link-build-timing.json)

### A trace the study can replay

The question asked for the birth name of a star of *Hwarang*. The smaller model with neighbors found the cast list, used both follow-ups on another cast member, and reported that it lacked the birth name. Direct title lookup identified Park Seo-joon but could not supply his birth name. The linked reader cited both the cast list and the actor’s biography, which identifies his birth name as Park Yong-gyu. Its answer passed the blind support check. This command replays the actual searches and source excerpts locally without another model call.

```sh
.venv/bin/python demo/library_transfer/eval/show_agent_trace.py \
  --stage interactive-hotpot-b --question H5a8e8d665542995085b3744e \
  --tier luna --arms nearby named linked --sources
```

## Grouping evidence from one named file

The second technique groups several original passages described by the same ingestion-time catalogue entry. In a separate library of 24 documents, 48 published questions named the source file. The six families were finance, fiction, research, motor-vehicle guidance, student-aid guidance and encyclopedia entries. Across both models, ordinary passages produced **73/96** fully supported answers, neighbors **72/96**, and 900-token evidence groups **73/96**. The 760-token version scored 71/96. On the 38 questions that survived an independent source-validity audit, neighbors scored 60/76 and 900-token groups scored 56/76. The 900-token groups averaged 28,576 full model tokens against 26,875 for neighbors. Their median times were 46.9 and 44.4 seconds, respectively. The passage controls were replayed from an earlier collection, so the timing comparison spans different host-load periods. Registered and validity-filtered results · [Resource measurements](interactive-bundle-c/paired-resource-costs.json)

The same technique did better in a different 30-file library where one model wrote 34 questions against real documents and another reviewed them. The questions omitted the filename. The 900-token groups produced **55/68** fully supported answers across the two model tiers, compared with **49/68** for each passage reader. They used 14 follow-ups and averaged 19,118 full tokens, compared with 22 follow-ups and 22,201 tokens for neighbors. Median agent time was 47.9 versus 47.4 seconds. Finance accounted for five of the six additional supported answers. Resampling the six families gave a range of −2.9 to +25.8 percentage points against neighbors. This result supports a targeted finance investigation. Across the other five families, the gain was one answer in 58. [Mixed-library results](interactive-bundle-unscoped/paired-source-groups.json) · Tool decisions

## Financial questions with a small evidence allowance

When the source supplies an actual table grid, the reader can index whole rows in advance. At retrieval it ranks those rows against the question and returns the original column headings alongside the top rows. We compared this with a conventional reader that returns the entire original table whenever it fits and otherwise searches short and long passages. Both readers got the same known file, question, token allowance and arithmetic.

Two separate sets of public TAT-QA financial reports contained 92 human-written subtraction questions in 72 tables and 42 percentage-change questions in 33 other tables. We could trace both operands uniquely to the original cells and reproduce the published result. At **160 source tokens**, ranked rows put both operands and their labels in view for **130/134** questions. The whole-table-or-passages reader did so for **95/134**. With the same conservative two-year calculator, the readers produced **88 versus 69** correctly grounded numbers. The gains were 55 versus 44 on subtraction and 33 versus 25 on percentage change. At 900 tokens, the whole-table reader got the very same 88 numeric answers that ranked rows got at 160. The calculator abstains when its row or year selector cannot resolve the question. This diagnostic scores values, signs and source operands. Paired calculation results · Source-coordinate qualification

An in-repository example asks for the percentage change in work-in-process inventory. The output includes the date headers, the units in thousands, and the original row with 2,370 and 2,929. From the repository root, run

```sh
.venv/bin/python demo/library_transfer/eval/show_table_rows.py \
  records/library-transfer-20261206/native-financial-fixture/corpus/finance-7bbb5ae226.md \
  'What is the percentage change in the value of work-in-process inventory between 2018 and 2019?' \
  --budget 160
```

The same command accepts CSV, TSV and JSON grids. The calculation experiments start with publisher-provided cell boundaries. Extracting comparable grids from PDF layouts is an additional ingestion task.

The local MCP adapter can recognize a numeric Markdown grid during ingestion and bind its headers and rows to their original file revision and line numbers. It falls back when a full governing header and one data row cannot fit. All 24 financial fixtures also contain report prose, so they use an explicit table search. Ordinary file search remains available for questions about the surrounding report. In a source replay, the adapter reproduced every returned character, token count and source location of the tested 160- and 900-token views on all 24 files. [Table adapter](../../demo/library_transfer/eval/financial_table_service.py) · Source replay

Across the full pool of 105 qualifying tables, the adapter also reproduced all 402 views for 134 questions at three evidence allowances. All 5,051 returned source locations resolved to the literal original text. Full replay

All 278 original financial reports included prose. Of their 1,668 published questions, 772 required a table alone, 507 required both the table and text, and 389 required text alone. The 134 audited questions belong to two selected families within the 497 table-only arithmetic questions. That is 8% of all published questions in this particular benchmark. [TAT-QA dataset](https://github.com/NExTplusplus/TAT-QA) · Arithmetic inclusion criteria

### What the two live models answered

We sampled 12 different reports from each arithmetic family, one published question per report. Both models answered every question three times with a different reader each time. The graders checked the signed result, units, compared periods, both original operands and the citations. Two blinded graders independently marked each of the 144 answers. Two cards needed a third reviewer. Frozen sample · Verified grading

| Reader | Fully supported /48 | Correct answers /48 | Mean source tokens | Mean full model tokens | Median agent seconds |
|---|---:|---:|---:|---:|---:|
| Whole table if it fits 160 tokens, otherwise search passages | 30 | 37 | 130 | 13,251 | 66.0 |
| Ranked original rows and headers, 160 tokens | **40** | 43 | 138 | 12,681 | 65.5 |
| Whole table, 900-token allowance | 38 | 44 | 168 | 12,718 | 66.2 |
| Whole table if it fits 160 tokens, otherwise ranked rows | 37 | 42 | 131 | 12,675 | 66.0 |

At equal source allowance, ranked rows gained 11 supported answers and lost one, a difference of **20.8 percentage points** with a 95% interval of **8.3 to 35.4** resampling tables. The smaller model improved from 11/24 to 18/24 and the larger from 19/24 to 22/24. Percentage change improved from 13/24 to 21/24. Subtraction improved from 17/24 to 19/24, with an interval that includes a loss. On the 11 tables too large for the 160-token opening, ranked rows and an unrestricted whole table each scored 15/22, versus 8/22 for the smaller conventional opening. Source-size routing gained seven supported answers overall with a paired interval of 2.1 to 29.2 points. Excluding one preflagged question with two different rows headed *Other receivables* left a 38/46 to 29/46 advantage for ranked rows. [Paired results](native-financial-rows/paired-financial-results.json) · Ambiguity sensitivity

The paired interval for full model tokens ranged from 12.0% lower to 0.1% higher. For agent time it ranged from 10.7% faster to 4.1% slower. Separate model sessions that received byte-identical prompts on 13 small tables agreed on support in 21 of 26 pairs, illustrating the noise in small single-tier results. [Paired costs](native-financial-rows/paired-financial-costs.json) · Identical-prompt repeat

In the work-in-process inventory example above, Luna calculated the same **19.1% decrease** with each 160-token reader. Its passage citation ended at file line 5. The original work-in-process values appear on line 6. With ranked rows the answer cited original grid row 5, which is file line 6, along with the year and unit headers. Only the second answer passed the full support check. This command prints both recorded answers and the exact text they received.

```sh
.venv/bin/python demo/library_transfer/eval/show_agent_trace.py \
  --stage native-financial-rows --question a30ab3a2-f930-4bf4-9b52-35c9c504d992 \
  --tier luna --arms table_first160 ranked_rows160 --sources
```

### When citation menus count against the model’s allowance

The native answer experiment limited original evidence tokens. In a separate local replay we charged for every token in the tool response, including the file identifiers, citation handles and first-use instructions for compact handles. We made 1,470 real MCP calls on the same 24 financial questions. Each reader used the largest complete evidence view that fit each model-visible allowance, chosen before inspecting the official operand locations. The metric below counts questions where the model could see both operands, the relevant headers and row labels. Protocol · Captured tool views · Exact source checks

| Source content and host display | 240 model-visible tokens | 400 | 700 |
|---|---:|---:|---:|
| Ordinary nearby passages, compact display | 19/24 | 19/24 | 22/24 |
| Nearby passages with the same original row citations, compact display | 19/24 | 20/24 | 22/24 |
| Whole table if it fits, then mixed passage search, compact display | 20/24 | 24/24 | 24/24 |
| Whole table if it fits, then ranked rows with citations, compact display | 20/24 | 24/24 | 24/24 |
| Whole table if it fits, then ranked rows with citations, raw MCP JSON | 16/24 | 22/24 | 24/24 |

At 240 tokens the raw row response could not fit any complete row view for four files. Reversible short handles made room for a row and its citation menu in all 24. The compact row and strong conventional reader each supplied complete evidence on 20 questions at that allowance, with two gains and two losses between them. At 400 tokens both supplied the evidence for all 24. The compact responses averaged 293 model-visible tokens with row citations and 244 with the conventional table reader. Exact source checks

We then repeated all 24 questions with both live models. This time both readers received the same 240-token allowance for the complete first tool response, including the guide and the same kind of verified row-and-header citation. The compact ranked-row reader got **34/48 fully supported answers** against **31/48** for the whole-table-or-passages reader. Ten pairs improved and seven regressed. The table-clustered 95% interval was **−12.5 to +27.1 percentage points**. The smaller model tied at 14/24. The larger model scored 20/24 versus 17/24. Subtraction favored rows 19/24 versus 14/24, while percentage change favored the conventional reader 17/24 versus 15/24. Omitting the preflagged ambiguous receivables question reduced the difference to **32/46 versus 31/46**. [Matched native results](native-financial-wire240/results.json) · Ambiguity sensitivity

The openings averaged 224 and 222 actual tool tokens, respectively. Original numbers and their labels were visible in 21 versus 18 of the 24 questions. The models used the short table citation in three row-reader answers and four conventional answers. Most cited physical rows or lines. Ranked rows averaged 13,051 full model tokens versus 13,287, with a paired interval of 7.1% fewer to 3.9% more. Median answer time was 7.37 versus 7.02 seconds. Mean answer time rose 13.8%, with an interval of 3.7% to 25.3%. Ten questions yielded byte-identical openings. On the 14 that differed, rows scored 16/28 versus 14/28. This trial leaves the size of an answer-quality advantage over a strong table-aware reader uncertain at equal product cost. Opening audit · [Usage and time](native-financial-wire240/window-cost-sensitivity.json) · Verified sessions and citation choices

### What the library already preserves in a spreadsheet

The library’s CSV and Excel extractor already prints every nonempty cell as `Header: value` and keeps its original row number. It takes the first nonempty row as the column header. We exported the 105 original grids to actual CSV files, ingested the bytes with the repository extractor, and ran its 500-token chunker with 50-token overlap. The comparison covers just the CSV table. It uses the same question, known file and local search ranker in every condition. All 1,599 repetitions of authored column labels and all 3,003 printed body-cell values were checked against original cells. Generated labels such as `column 2` received no source-header credit. [Repository extractor](../../src/fli/extraction.py) · Export and source audit

| Reader for the CSV | Both operands and labels at 160 source tokens /134 | At 300 | At 900 | Grounded numeric answers at 160 /134 |
|---|---:|---:|---:|---:|
| the library 500-token chunks and a neighbor | 79 | 118 | 132 | 56 |
| Search the existing printed rows | 96 | 119 | 134 | 69 |
| Search printed rows and include the remaining governing header lines | 125 | 132 | 134 | 88 |
| Rank compact original rows and include the governing headers | 130 | 134 | 134 | 88 |

Ninety of the 105 grids had two to five opening header or group rows. For example, the first row may say *Year ended* while the next row supplies the actual years. At 160 tokens, searching The library’s existing printed rows exposed both numbers on 127 of 134 questions, but the supporting labels on only 96. Returning the additional header lines raised that to 125. The compact layout raised it to 130, a five-question difference with a paired table-level interval of 0.8 to 7.3 percentage points. With the same calculator, both header-aware renderings grounded 88 correct numeric results. At 900 tokens they exposed complete evidence on all 134 questions, averaging 327 source tokens for labeled rows and 219 for compact rows. the study can build on the existing extractor by indexing its labeled rows, retaining the governing header range, and returning that range with selected rows. [Source evidence](library-csv-finance/results.json) · Calculator comparison

The CSV replay scored the actual sheet row and column of each original value or repeated label. The offline passage formatter also prints a line range in the extracted text. One export contains a blank physical row and another crosses the extractor’s 25-row section break, so those display-line numbers can differ from the `Row n` printed by the library. The original cell coordinates used for scoring are stored with each view. Returned views and original cells

For a concrete example, ask how equity method investments changed between 2018 and 2020. The library’s labeled row 10 already gives both dates and the values 26 and 19. The unit *in millions* appears on row 2. Including that row lets the assistant support a decrease of 7 million. Run this command to see what each 160-token opening actually contained.

```sh
.venv/bin/python -m demo.library_transfer.eval.show_library_csv --arms labeled_rows labeled_headers
```

## How much do authored government headings add?

**The first accuracy gain did not carry over to two new agencies.** With the same 300-token allowance, authored sections produced 54/64 fully supported answers on Social Security and VA questions versus 46/64 for short passages. On independent DMV and student-aid articles the same readers scored 38/64 and 39/64. Short passages with neighbors scored 35/64 at 125-token passage size and 39/64 at 190 tokens on the new agencies. Across all 64 questions and both models, sections scored 92/128 versus 85/128 for short passages, a gain of 5.5 percentage points with a source-paired 95% interval from −4.7 to +15.6. Mean full provider use was 12,860 versus 12,854 tokens and timing varied with retries. The evidence supports retaining short-passage controls when evaluating compact guidance. [Independent six-reader results, source quality and retry-aware costs](doc2dial-neighbor-transfer/handoff.md)

We selected two previously unused libraries from the official Doc2Dial government collection. Each held 48 different articles and 16 independently written first questions, eight about Social Security and eight about veterans’ benefits. The libraries contain roughly 79,100 words in total. Their articles, questions and normalized page titles are disjoint. DMV and student-aid articles served as distractors. Every qualifying question-bearing file from those two domains had already appeared in the earlier trials. Source selection

At a 300-token allowance across the full library, a search that ranked the authored sections returned every officially marked answer passage on 25/32 questions. The same hybrid search over ordinary 500-token passages scored 9/32, and including a neighbor scored 8/32. Smaller retrieval units explained most of that difference. Keeping the same number and sizes of sections but shifting the boundaries scored 22/32. Ordinary 125-token passages scored 24/32. Those 125-token passages tied the authored sections on the first library and finished one question behind on the independent second library. With the correct source file selected and 5,500 tokens available, every primary reader retrieved all marked evidence on 32/32. [Paired source comparisons](doc2dial-direct-sections/paired-summary.json) · Ordinary short passages on the second library

Many of these first-turn questions introduce a subject. On 24/32 questions, the official supporting text is already in the first 300 tokens of the correct article. Searching authored sections ranked the correct article first on 29/32, versus 27/32 for ordinary short passages and 22/32 for ordinary 500-token passages. A source audit also found that only 17/32 published replies responsively answered the question and could be substantiated by their marked text. On that subset, both genuine and shifted sections exposed the marked evidence on 14/17. These figures measure access to evidence. First-page check · Question validity

In 128 randomized, warm local searches per strategy at the 300-token allowance, median retrieval took 7.6 ms for authored sections, 7.6 ms for 500-token passages and 8.2 ms for 125-token passages. Their respective 95th percentiles were 48, 64 and 66 ms on the shared host. Authored sections used 870 search units across the two libraries; short passages used 858, and 500-token passages used 241. Authored sections returned an average of 296 source tokens versus 281 for the short passages. [Exact returned ranges and lookup timings](doc2dial-direct-sections/chosen-query-cost.json)

Both live models subsequently answered all 32 government questions using each of four readers. At the same 300-token allowance, authored sections produced **54/64 fully supported answers**, compared with **46/64** for ordinary 125-token passages, **45/64** for shifted sections of the same lengths and **34/64** for ordinary 500-token passages. Against short passages, the first and second library each scored 27 versus 23 out of 32. The smaller model went from 19 to 24 supported answers and the stronger model from 27 to 30. There were 11 gains and three losses, a difference of +12.5 percentage points with a source-clustered 95% interval of 0.0 to +25.0. On the 17 questions with a usable published key, the corresponding counts were 30 versus 25 out of 34, with a wider interval of −5.9 to +35.3 points. [Both panels, model tiers, controls and intervals](native-doc2dial-sections/results.json)

For example, a veteran asked about the premium waiver for a policyholder with a total disability. Both models could explain the waiver from the short passage. With the section, both could also cite the document’s usual one-year limit for retroactive waivers. The reverse happened on a question about support outside VA. The short passages gave both models direct evidence about other departments and community organizations, whereas the selected section concerned non-VA hospitals. Across the trial, the two readers each averaged about 12,848 total model tokens. Median native answer time was 18.64 seconds with authored sections and 20.83 with short passages. The estimate for mean time ranged from 13.3% faster to 4.3% slower. These results support testing direct heading-bounded retrieval on compact government guidance with a tight initial reading budget. Original evidence shown · Captured answers · Blinded reviews

## Changing the existing the library chunk target

We replayed the actual extractor, chunker and neighbor renderer twice on the same 64 questions. The two libraries contained 143 distinct files, and the questions came from 46 source documents. We changed the chunk target from 500 to 5,000 tokens, kept 50 tokens of overlap, and gave both models the same 5,500-token evidence allowance. We checked 36,694 returned source coordinates before answering. This test preserves The library’s existing section boundaries. Frozen source replay on the first library · Second library

| Outcome | 500 target | 5,000 target |
|---|---:|---:|
| Fully supported answers across both models | **105/128** | 102/128 |
| Correct answers, irrespective of citation support | 110/128 | 111/128 |
| Complete reference evidence on questions with a verifiable source target | 59/63 | 56/63 |
| Fully supported on the first / second library | 46/58 and 59/70 | 43/58 and 59/70 |
| Mean total provider tokens per answer | 17,978 | 18,120 |
| Median native answer time on the shared host | 17.46 s | 17.18 s |
| Indexed chunks across both libraries | 1,650 | 847 |
| Local persisted vectors, lexical index and source coordinates | 11.57 MB | 8.72 MB |

The larger target improved 17 paired outcomes and worsened 20. The estimated difference in fully supported answers was −2.3 percentage points, with a source-clustered 95% interval from −11.0 to +6.3. The smaller model went from 45 to 42 supported answers out of 64. The stronger model scored 60/64 both ways. Encyclopedia questions went from 45 to 37 supported answers out of 48, while fiction went from 37 to 40 out of 50. Across all six genres, the mean end-to-end response time changed by −0.6%, with an interval from −6.4% to +5.4%. [Paired answer outcomes and costs](production-window-5500/results.json) · Paired cases where the available evidence changed

The clear improvement was smaller index storage. Warm local search moved from 10.1 to 8.6 ms at the median and from 62 to 79 ms at the 95th percentile. The larger target concentrated the evidence in fewer files, from 3.83 to 2.55 per answer on average.These measurements support treating chunk size as a storage and coverage tradeoff when designing the library. [Local index and retrieval measurements](production-window-5500/local-costs.json) · Returned-file distribution

## Do support articles benefit from opening their designated answer?

Two fresh libraries of 72 original IBM support notes each contained 24 independently written forum questions. At a 300-token opening, short passages with ordinary neighbors exposed every marked answer span on 19/48 questions. Returning the beginning of an authored answer or resolution field scored 20/48, compared with 13/48 for independently ranked passages. Opening the ordinary physical neighbor under the same activation rule also scored 20/48. Separately ranking the contents of the designated answer field scored 15/48. The first library favored ordinary neighbors 9–6, and the second favored the start of the answer field 14–10. The source-clustered interval for the net one-question advantage over ordinary neighbors ran from −10.4 to +12.5 percentage points. All comparisons use the true original article title in every indexed unit. [Data, paired outcomes, and examples](techqa-field-pairs/readout.md)

The optional field opening reused the existing passage vectors and averaged 287 cited source tokens. The additional revision-bound field addresses occupied 38 KB across 144 notes. The same parser identified a verifiable question/answer or problem/resolution link in 432/512 further IBM notes, 0/488 government guidance files, and 0/1,169 papers. Among the 48 IBM test questions, the first hit activated the rule on 25. It reached a field containing the whole official answer on 13. The same-named answer field would have been chosen on all 25. Every scored result here concerns evidence returned by local search. Resource measurements · Cross-collection prevalence
