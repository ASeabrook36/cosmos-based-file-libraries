# Try a nearby passage, section or chapter

The demo takes a UTF-8 source file and a question. It searches overlapping 500-token passages with BM25 and the pinned local MiniLM encoder. The three highest-ranked nonoverlapping hits supply an identical opening to both readers. Each hit offers a nearby passage, an intermediate read and a long read, with the full price visible. An agent can open up to two options within a total of 5,500 source tokens.

From the repository root, try an original personnel fact sheet with this command.

```sh
.venv/bin/python -m demo.library_transfer.hierarchy_navigation \
  --file demo/library_transfer/fixture/corpus/annual-leave.md \
  --question 'When can an employee carry annual leave over?' \
  --interface headings --open H1M
```

Omit `--open` to see the preview and all prices first. Set `--interface windows` to see conventional source windows at precisely the same prices. For this example, both readers receive a 320-token opening and show 236 tokens for `H1M`. In the heading interface it opens “Supervisor and Employee Responsibilities” from the original. The ordinary reader opens a contiguous cut around the same hit. Supply a different file and question to explore other documents. `--cache PATH` keeps local embeddings in SQLite for subsequent searches. The [local encoder instructions](../reader/README.md) describe the pinned weights.

When a recognized authored unit fits within 5,000 rendered tokens, the heading interface offers its original text and heading. An absent, very short or oversized unit uses the ordinary window. Source ranges carry original file hashes and Unicode character offsets. The named price covers citation labels as well as text. The two-reader comparison matches the cost for each option. Each agent decides how many options to open and which prices to pay.

## Run the recorded comparison

The experiment used 23 previously untested whole files from six published document families. Each original question had a selected source file and four answer choices. The opening and options were frozen before model answers. The native trials used one stdio MCP tool, `read_source`, and the same tool budget on both models. Each call's text is checked against both the transcript and the underlying source revision.

```sh
.venv/bin/pytest -q demo/library_transfer/hierarchy_navigation
.venv/bin/python -m demo.library_transfer.hierarchy_navigation.qualified_trial stdio
.venv/bin/python -m demo.library_transfer.hierarchy_navigation.qualified_trial verify
.venv/bin/python -m demo.library_transfer.hierarchy_navigation.boundary_audit
.venv/bin/python -m demo.library_transfer.hierarchy_navigation.qualified_trial report
.venv/bin/python -m demo.library_transfer.hierarchy_navigation.choices
```

These commands run locally and replay existing receipts. The separate live trial uses included Codex sessions. The parser audit independently reviews each proposed heading, ending and level from original source context. For example, it confirmed that Article 30 ended before Article 31. It found that a running page label combining “424” and the author’s name had been mistaken for a section in a novel. It confirmed all three properties for 18 of the 46 distinct inferred original intervals.

## What happened in the fresh files

The heading interface produced 12 fully supported answers in 46 model-question pairs, compared with nine for the equal-price ordinary windows. There were five paired wins and two losses, a difference of 6.5 percentage points with a paired 95% interval from −2.2 to +15.2 points. Four of the five wins followed an ordinary nearby or fallback read. One involved an independently verified whole section. One loss followed two chapter opens in a scientific paper. On the ten questions where the source audit verified a genuinely different available unit, the heading reader supported five answers and the ordinary reader six across both models.

Both models chose fewer second reads with the heading menu. In total they still received more original source, averaging 3,309 tokens per answer compared with 2,959, and their observed median running times increased. The first local index build over all 540,311 source words took 157 seconds. The same original passage vectors served both conditions.

[Trial protocol](protocol.md) · [Pre-answer parser correction](qualified-protocol.md) · [Source and cost comparison](../../../records/library-transfer-20261206/hierarchy-navigation-independent.md) · [Actual choices and paired examples](../../../records/library-transfer-20261206/hierarchy-navigation-choices.md) · Archived verified tool parity
