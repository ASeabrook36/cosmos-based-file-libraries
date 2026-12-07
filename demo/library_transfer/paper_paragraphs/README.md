# Compare paper paragraphs with ordinary passage retrieval

A reader asks a question while a paper is open. At ingestion, the paragraph reader makes each original paragraph a separate searchable entry. Both dense and lexical search use its actual words. The reader returns the highest-ranked paragraphs within 900 tokens including citations. When a paragraph will not fit, a smaller shared passage index locates an excerpt inside it. Every character in the returned answer context comes from that original paper.

The flat control indexes overlapping 425-token passages. The neighbor control can include an adjacent 425-token passage. The displaced control preserves the exact distribution of paragraph word counts within the same paper but moves the cuts across the ordinary text. All paths have the same original source, search formula, citation format and reading allowance. No model writes or invents paragraph boundaries.

The independent selection reserves 64 distinct previously unused scientific papers and 64 original human questions. The [protocol](protocol.md) fixes which comparisons count. QASPER annotators select whole paragraphs when identifying evidence, and can highlight shorter parts. That method can favor whole paragraphs on the location score. The test therefore reports whether a genuine model gives a correct and fully supported answer, accepts genuinely equivalent passages beyond the marked location, and separately checks complete literal answers. The earlier development source check covers a different set of papers.

## Replay a question

From the repository root, list the panel, paper title, original question and stable identifier.

```bash
.venv/bin/python -m demo.library_transfer.paper_paragraphs.show --list
```

Once its source panel finishes, compare the material delivered to the model on a question about a paper's corpus and software.

```bash
.venv/bin/python -m demo.library_transfer.paper_paragraphs.show 280f863c --arm paragraph
.venv/bin/python -m demo.library_transfer.paper_paragraphs.show 280f863c --arm near425
```

Adding `--model luna` or `--model sol` displays the genuine response and its blinded grade after that 16-paper block finishes. Each paper has one question and each question has four native retrieval paths. All four paths use the same prompt for each model tier.

## Verify the comparison

The four native workers are shared with the preceding menu trial. Each panel waits for its two predecessor slots to finish before issuing included-Codex requests. Each attempt has its own account-level quota observation. The source evaluation, local viewer and receipt verification can run offline.

```bash
.venv/bin/python -m demo.library_transfer.paper_paragraphs.score pooled
.venv/bin/python -m demo.library_transfer.paper_paragraphs.native A verify
.venv/bin/python -m demo.library_transfer.paper_paragraphs.native B verify
.venv/bin/python -m demo.library_transfer.paper_paragraphs.report
```

The source reader uses the [public QASPER release](https://allenai.org/data/qasper). The recorded input fingerprints, original questions, revision hashes, original answers and original citation ranges are retained in the confirmation folder.
