# Replicating direct whole-section retrieval

Two public QASPER release splits supply 72 original human questions in 72 previously unused scientific papers. Each paper is the active document for its question. The two samples each contain 32 questions selected under the same wording and subject-area rules and four additional questions that explicitly request two kinds of evidence. The selection excludes prior paper titles, document and abstract fingerprints, and the original 85-paper development set. [Selection protocol](protocol.md) · [Two-factor supplement](two-factor.md) · Source lock

All readers see the same question and already know which complete paper the user is reading. The direct candidate indexes and ranks the entire text of each authored section. If a selected section will fit, the reader returns it in full. Otherwise a common 190-token locator identifies a smaller excerpt within the selected section. Fixed 500- and 5,000-token readers and small-leaf baselines use the same hybrid ranker and renderer. The other controls return the original source in order while placing index boundaries differently. They preserve each original section’s character count, token count, or count of whole prose paragraphs. The character-matched and token-matched controls may break a paragraph. The paragraph-count control keeps each paragraph intact. The comparison tests whether grouping the author’s material together makes relevant information easier to find and cite. [Unchanged reader](../paper_tree/README.md) · Frozen comparison

The source reader is tested at 900 and 5,500 rendered tokens. Every available participant has a positive text reference with a completely located original human evidence path. Exact-source outcomes require the complete path. The sensitivities recognize other official answers and separate items where an independent reviewer judged the reference and its original paragraphs sufficient. The full sample includes incomplete and disputed published references. [Independent source review](../../../records/library-transfer-20261206/paper-section-transfer/source-audit/readout.md) · Single-node evidence opportunities

The two answer-model tiers each run the same five readers at 900 tokens. Each question and reader starts a fresh subscription session. Two independent answer graders score correct answers and correct answers supported by the answer’s own citations. A third adjudicates disagreement. Serving input, cached input, output, timing and source budget are distinct from experiment-only grading costs. Every call passes the repository's original included-subscription guard and stays below its admission ceiling. Existing source and session receipts can be replayed offline.

```sh
.venv/bin/python -m demo.library_transfer.paper_replication.selection
.venv/bin/python -m demo.library_transfer.paper_replication.two_factor
.venv/bin/python -m demo.library_transfer.paper_replication.source_run A
.venv/bin/python -m demo.library_transfer.paper_replication.source_run B
.venv/bin/python -m demo.library_transfer.paper_replication.report A
.venv/bin/python -m demo.library_transfer.paper_replication.report B
.venv/bin/python -m demo.library_transfer.paper_replication.ordinary A
.venv/bin/python -m demo.library_transfer.paper_replication.ordinary B
.venv/bin/python -m demo.library_transfer.paper_replication.ordinary report
.venv/bin/python -m demo.library_transfer.paper_replication.native_report
```

The paper archives emphasize natural language processing. The corpus tests within-file retrieval. Question strata, source eligibility and broad subject balance are part of the sample design. The samples cannot estimate the prevalence of such questions in other file libraries.

## Replay a question with its original passages

The first example asks which six languages a paper studied. It illustrates a limitation of exact-highlight scoring. Several readers include all six language names even when they miss the particular paragraph that an annotator highlighted. The second example asks how a paper defines similar equations. The fixed 500-token reader finds the annotated definition, while the section reader opens other parts of the paper. Both commands print each original source range, its heading, and how many tokens it added to the answer context. Add `--native` after the answer and grading receipts for the panel have been verified to see what both models actually answered.

```sh
.venv/bin/python -m demo.library_transfer.paper_replication.show A e755fb5 --arms authorSection fixed500 fixed5000 --full
.venv/bin/python -m demo.library_transfer.paper_replication.show B 8dd8e55 --arms authorSection fixed500 leafOnly --full
```
