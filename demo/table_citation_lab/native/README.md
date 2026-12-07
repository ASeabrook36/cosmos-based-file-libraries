# Native Office table citations

One short citation can open a result in its original Word table or Excel worksheet, with the original row and the column headers that give its values meaning. In the first test this made correct answers easier to verify on both models. The second test showed that removing most labels saved input tokens at the cost of some answer support.

## Show the study

From the project root, run this offline replay.

```sh
.venv/bin/python -m demo.table_citation_lab.native.show_example
```

The example uses two actual Luna answers to a South Dakota rankings question. Both say **29th for one-year numeric change and 21st for cumulative numeric change**. The current reader cites row 52, which contains 18 numbers and strings. The other answer cites `[R3]`. The saved citation reopens the original Census workbook and returns the physical paths for the two figures.

| Data cell | Original headers governing that cell |
| --- | --- |
| P52 = 29 | P3:S3 national ranking → P4:Q4 July 2022–July 2023 change → P5 Number |
| R52 = 21 | P3:S3 national ranking → R4:S4 April 2020–July 2023 change → R5 Number |

Saved answers contain the original file digest, worksheet or Word table identity through the pinned target, and a binding for each short label. The opener checks the original bytes before returning the row, its headers, and column paths. A changed file revision, different library identity, or altered saved binding fails to open. Sheet names, row numbers and Word table ordinals keep identically named tables and dates apart. A library can move if its publisher supplies the same explicit library ID. Verified native openings

## Original Office comparison

Sixteen new questions covered a U.S. GSA Word table, three R data worksheets and a Census workbook with three levels of merged headers. The original files contain **1,165 citable data rows**. The same local search returned identical lines and metadata to the two answer conditions. One condition also showed short row labels and a sentence explaining them. Both arms had the evidence for 15 questions. Neither received the car observation needed for the sixteenth. [Sources](SOURCES.md) · [Questions](questions.json) · Evidence audit

| Model | Factually correct | Fully supported | Mean packet input tokens | Mean answer output tokens | Mean model seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Luna, current → labeled | 15 → 15 / 16 | **11 → 15 / 16** | 1,731.7 → 1,905.7 | 61.8 → 48.8 | 4.36 → 4.41 |
| Sol, current → labeled | 15 → 15 / 16 | **12 → 15 / 16** | 1,731.7 → 1,905.7 | 67.5 → 48.8 | 4.73 → 4.46 |

Both models used a short label in 15 of 16 answers. Each cited 18 distinct native target occurrences across questions. All 18 were gold evidence and independently reopened. Of the 784 labels offered across the 16 packets, most were unused. One flat data question exposed 132 row labels. Local median search took 0.275 ms for the current reader and 0.319 ms with labels. Opening a verified library took a median 15.5 and 89.6 ms, respectively, on this machine. [Model measurements](../../../records/table-citation-lab-20261206/native/summary.json) · [Local measurements](../../../records/table-citation-lab-20261206/native/local-timing.json)

Luna gained support on three Census header distinctions and one flat event lookup. Sol gained it on three flat-table lookups. Both were already fully supported on all four Word questions. Adding a citation did not repair the missing search hit. Blind grades

## Limiting labels on a second set of files

We froze a rule that labels at most four rows. It looks for complete text values or numbers repeated in the question, prioritizes rarer matches among the retrieved rows, and leaves tied groups unlabeled when the group would exceed four. It can withhold every label. All source rows and ordinary line references remain available. We then compared this rule with dense labels on 12 new questions about two different workbooks. These included seasonal lodging rates, same-named destinations in different states, merged year headers, comparison across five states, and a largest-rate question with four possible seasons. [Frozen protocol](sparse/protocol.md) · [Questions](sparse/questions.json) · [Sources and importer limitations](sparse/SOURCES.md)

All 28 required row occurrences in the 724-row corpus reached both conditions. Dense labeling offered 461 labels including all 28 gold row occurrences. Sparse labeling offered 25 including 19 gold occurrences. Mean packet input fell **111 tokens**, from 1,941.8 to 1,830.6. The source text occupied most of the packet, so removing 95% of the labels cut total packet size by 5.7%. Matched packet audit

| Model | Factually correct | Fully supported | Mean answer output tokens | Mean model seconds |
| --- | ---: | ---: | ---: | ---: |
| Luna, dense → sparse | 12 → 11 / 12 | **11 → 10 / 12** | 56.2 → 63.2 | 4.31 → 5.07 |
| Sol, dense → sparse | 12 → 12 / 12 | **12 → 10 / 12** | 62.3 → 71.6 | 5.43 → 4.77 |

Luna cited 25 gold row targets with dense labels and 16 with sparse labels. Sol cited 28 and 16. Plain source-range references were also available in every condition. Luna's one factual loss reflected an otherwise correct rate of 189 without its dollar unit under the reviewers' grading rule. All issued citations in the final answers reopened. Local median search took 0.367 ms with dense labels and 0.735 ms with sparse labels. [Measured outcomes](../../../records/table-citation-lab-20261206/native/sparse/summary.json) · [Local timing](../../../records/table-citation-lab-20261206/native/sparse/local-timing.json)

Two failures suggest different product changes. When a question required five seasonal rates, the cap withheld some of the necessary labels. The models then cited some rows without the header identifying the lodging column. On the largest-rate question both sparse answers cited only the winning row, even though all four comparator rows had labels. The winner's row establishes its price and dates. Establishing a maximum requires the competing prices too. A citation covering an explicitly selected set of comparison rows is a candidate for a separate test. Blind grades

## Scope of the evidence

The trials measured answer citation behavior given the same retrieved evidence. Models answered fixed, one-search packets in independent, counterbalanced subscription sessions. Factual correctness required every requested fact. Fully supported answers also had to cite material establishing every claim. Two blinded GPT-6.2 Sol reviews independently evaluated each distinct normalized case. A third reviewed disagreements. Raw session events, answer bindings and judge receipts replay offline. A supplementary exact-line check uses the predeclared native rows and full header lines. On the first panel it exactly reproduced the supported counts. On the second, one Sol answer explicitly cited every required line collectively, but its citations did not support each individual claim where the model put them. First coordinate audit · Second coordinate audit

The first two panels cover five public files, including two historical editions of the same Census series. They support a claim about the usefulness of coordinate-bound evidence on these layouts. The current implementation supports verified flat Word and Excel tables and single-sheet grids with declared merged header layers. It declines ambiguous repeated or incomplete full column paths. File-level titles, publication notes, prose exceptions and units supplied only by display formatting require their own evidence. The service returns native coordinates and values. A graphical Word or Excel viewer is a separate integration. The pilot checks original bytes when opening a citation, and currently re-verifies the library at reader startup.

Both models used included Codex quota. Gross input, cached input and output are recorded separately. Session timings include model processing and service variation while other evaluations were running. No Azure requests, Cosmos request units, paid token prices or live vector-search latency were measured.

## Offline replay

```sh
.venv/bin/python -m demo.table_citation_lab.native.prepare --verify
.venv/bin/python -m demo.table_citation_lab.native.run_answers both --verify
.venv/bin/python -m demo.table_citation_lab.native.grade
.venv/bin/python -m demo.table_citation_lab.native.verify_reviews
.venv/bin/python -m demo.table_citation_lab.native.summarize --verify
.venv/bin/python -m demo.table_citation_lab.native.coordinate_check

.venv/bin/python -m demo.table_citation_lab.native.sparse.prepare --verify
.venv/bin/python -m demo.table_citation_lab.native.run_answers both --sparse --verify
.venv/bin/python -m demo.table_citation_lab.native.sparse.grade
.venv/bin/python -m demo.table_citation_lab.native.verify_reviews --sparse
.venv/bin/python -m demo.table_citation_lab.native.summarize --sparse --verify
.venv/bin/python -m demo.table_citation_lab.native.coordinate_check --sparse
.venv/bin/pytest -q tests/test_native_table_citations_mcp.py
```

To run the native MCP reader against local files, publish them with the existing importer and give both the original files and the verified corpus to the reader. Use a new destination for each import. This example builds the public demonstration library in a fresh temporary directory.

```sh
trial_dir=$(mktemp -d)
originals=demo/table_citation_lab/native/originals
.venv/bin/python -m fli_demo.file_library_import "$originals" "$trial_dir/published"
.venv/bin/python -m fli_demo.native_table_citations_mcp --corpus "$trial_dir/published/corpus" --originals "$originals" --library-id public-office-citation-pilot
```

A client calls `search_passages`, saves the result of `bind_answer_citations` with its final answer, and can later call `open_row_citation` with a label and the saved binding. The bounded alternative has the same MCP interface and runs as `fli_demo.native_table_citations_sparse_mcp`.

The [complete comparison follow-up](groups/README.md) tests a single citation for all members of an explicitly named group, with the individual citations and a verified membership inventory available in both conditions.

Across all three native panels, 40 questions on six distinct originals produced **160 answer sessions** and **82 independent review sessions**. The session audit found 242 distinct Codex threads. The included-quota meter stayed between 10% and 15% used during these native runs. Cross-panel session and quota audit
