# Fixed-size and authored section retrieval on public scientific papers

This local experiment compares what an index ranks with how much original source its reader returns. It searches 85 complete QASPER scientific papers with one original human question per paper. Every arm searches the same identified paper. The QASPER corpus emphasizes natural language processing, so transfer to other scientific disciplines remains unmeasured. The exact source key was independently frozen for the preceding paper study. The present hierarchy protocol and code were then frozen before generating its packets. [Selection and source limits](../paper_overviews/README.md) · [Hierarchy protocol](protocol.md) · Frozen experiment

The direct readers rank 500-token windows, 5,000-token windows, publisher section bodies or the complete content of supplied parent and child nodes. Each anchored direct arm can find an affordable part of an oversized node using the same source locator. Whole-only alternatives skip units that exceed the remaining budget. Small-leaf readers use identical 190-token retrieval and either return those passages or expand them with the fixed, matched or original enclosing parents. The matched boundaries preserve all subtree source character lengths and fanout. The original hierarchy uses only parent labels supplied in the published section path. A separate reader returns the entire paper if one original cited card fits and otherwise falls back to 500-token retrieval.

The two display limits are 900 and 5,500 cl100k tokens including citations. The index processes the full text of every node on the CPU. Every output stores source character ranges, rendered text hash, complete or anchored expansion events, actual evidence cost and timing. The evaluator reconstructs the original text before checking all accepted human-highlight alternatives. Fifteen questions without a complete text-only highlight path remain in all operational metrics.

```sh
.venv/bin/python -m pytest -q demo/library_transfer/paper_tree
.venv/bin/python -m demo.library_transfer.paper_tree.trial
.venv/bin/python -m demo.library_transfer.paper_tree.score
.venv/bin/python -m demo.library_transfer.paper_tree.storage
.venv/bin/python -m demo.library_transfer.paper_tree.budget_policy
.venv/bin/python -m demo.library_transfer.paper_tree.token_match
.venv/bin/python -m demo.library_transfer.paper_tree.summary
```

The full study uses the original local `paper-overviews` corpus, evidence labels and pinned CPU encoder. No answer model or external service runs during these commands. Paired summary and resource costs · [Full results by question type, nesting and available document budget](../../../records/library-transfer-20261206/paper-overviews/hierarchy/readout.md)
