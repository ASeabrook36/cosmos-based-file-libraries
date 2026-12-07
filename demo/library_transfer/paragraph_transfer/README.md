# Inspect previously unseen paragraphs and speaker turns

The trial searches an active original file in three different benchmark families. SQuAD users ask short questions about encyclopedic prose. QASPER users ask about a scientific paper. QMSum users ask about discussions in academic, product and committee meetings. The original sources and all ten readers were selected and frozen before any retrieval score.

Each physical paragraph or speaker turn can be an index entry. A compact alternative groups adjacent full entries to about 190 tokens. Each strategy has its own control made by moving every cut while keeping exactly the same distribution of word counts. Ordinary passages at 85, 190 and 425 tokens and the nearest-neighbor variants form the serving comparisons. Every returned range has original character coordinates, a citation and a verified checksum.

```bash
.venv/bin/python -m demo.library_transfer.paragraph_transfer.show --family qasper --list
.venv/bin/python -m demo.library_transfer.paragraph_transfer.show 5455b3cd --arm paragraph --budget 900
.venv/bin/python -m demo.library_transfer.paragraph_transfer.show 5455b3cd --arm near425 --budget 900
```

The [protocol](protocol.md) defines endpoints and selection. The source-only inventory gives the independent human evidence denominators. The separate meeting token audit preserves a regression and its correction. The full reports use the corrected source-content positions. Medical or legal statements in sources or questions are historical quoted data from the releases.

Original releases are [SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/), [QASPER](https://allenai.org/data/qasper), and [QMSum](https://github.com/Yale-LILY/QMSum/tree/83d7768c1f2b4dfeb091385d3dc7e239b8e5bb7e). The frozen source IDs and hashes are recorded in the experiment directory.
