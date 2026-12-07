# Searching research papers for findings and complete lists

The public QASPER v0.3 release contains questions written by people looking at research-paper abstracts and independently recorded source annotations. This test selects 85 previously unused papers and one original question per paper. Each reader searches the selected paper under a 900-token evidence limit. Paper identity is given to every reader. The test measures whether each packet contains every officially highlighted word. The published question and answer annotations are available from the [QASPER authors](https://allenai.org/data/qasper).

Of the 85 original questions, two ask about the paper's general contribution, 23 ask about particular findings, limitations or research plans, and 60 request a bounded list. The selected papers do not estimate how frequently people ask those kinds of questions across other file libraries.

The original frozen evaluator finds 58 complete literal sentence-highlight labels. A separately sealed source-side pass recognizes whole original section names and highlights spanning paragraph breaks. Its 70 complete text-only labels include all 58 original labels. The 15 remaining questions comprise eight requiring figure or table images, six without a positive nonboolean canonical answer, and one with an incomplete literal text highlight. The corrected proof fits in a single 190-token source span on 50 questions. Eleven more fit in 425 tokens and five more fit in 900. Four need a wider contiguous span. All four have short exact highlights costing 121–181 tokens including citations when fetched separately.

Read the [selection and retrieval protocol](protocol.md), the [exact coordinate correction](source_repair.py), the [lexical section-digest comparison](../../../records/library-transfer-20261206/paper-overviews/digest/readout.md), and the [counterbalanced search timings](../../../records/library-transfer-20261206/paper-overviews/digest/counterbalanced-timing.json). All retrieval packets carry revision hashes and original character coordinates. The lexical controls returned approximately 886–889 tokens on average. Complete human-highlight coverage was 30/70 for ordinary BM25 passages, 23/70 for nearby text, 24/70 for equal-sized passages diversified by section, 15/70 for headings, 16/70 for headings plus leading sentences, 18/70 for headings plus diverse central sentences, and 22/70 when protecting the top ordinary passage before opening sections. All 16 central-summary versus flat wins or losses involved a question answerable within 190 contiguous tokens.

In the separate hybrid lexical and dense experiment, full human-highlight coverage was 31/70 for ordinary passages, 30/70 for nearby text, 32/70 for ordinary 425-token passages with adjacency, 30/70 for the existing structure-aware reader, 27/70 for section diversification, 20/70 for section-index-first grouping, and 28/70 for the author abstract followed by ordinary hits. The section-first reader gained one case and lost 12 against ordinary passages. The original structure reader gained six and lost seven. Median local query times across arms ranged from about 9 to 13 milliseconds under shared load. The source test includes separate results for lists, findings, source geometry, and release splits. [Hybrid results and paired differences](../../../records/library-transfer-20261206/paper-overviews/crossline-readout.md)

The authors' abstract provides a useful test of source-label completeness. For the paper on phonetic language identification it explicitly states the new model, inputs and experimental improvement required by the official answer. The benchmark instead highlights a paragraph in the introduction. Returning the entire abstract is a real example of useful alternative evidence receiving zero under exact-highlight evaluation. For the socialbot proposal, the abstract describes its broad themes but leaves out several required innovations that the body's novelty list provides. A single-analyst source audit found a completely sufficient abstract for one of the 22 positive targets among the 25 synthesis-oriented questions. None of these figures measures generated-answer correctness.

Reproduce locally with the original archive at the path configured in select.py, the bundled virtual environment and the pre-existing local encoder.

```sh
.venv/bin/python -m demo.library_transfer.paper_overviews.freeze
.venv/bin/python -m demo.library_transfer.paper_overviews.source_repair
.venv/bin/python -m demo.library_transfer.paper_overviews.expanded_report --geometry-only
.venv/bin/python -m demo.library_transfer.paper_overviews.trial
.venv/bin/python -m demo.library_transfer.paper_overviews.score
.venv/bin/python -m demo.library_transfer.paper_overviews.expanded_report
.venv/bin/python -m demo.library_transfer.paper_overviews.digest
.venv/bin/python -m demo.library_transfer.paper_overviews.digest_report
.venv/bin/python -m pytest -q demo/library_transfer/paper_overviews
```
