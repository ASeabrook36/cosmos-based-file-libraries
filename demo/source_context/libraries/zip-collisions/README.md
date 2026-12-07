# When a ZIP matches several official rows

This study asks 16 fresh questions about duplicated ZIP identifiers in the GSA FY2026 and FY2027 records. It tests whether a reader distinguishes three different situations. Some fields have multiple possible values for an unspecified locality, some become definite when the user names a county or destination, and some agree across all candidate rows. Two questions request a complete name-to-amount mapping. Two compare fiscal editions and two use genuinely unique ZIPs as controls. Each question is answerable from the specified rows. A conditional list can be the correct answer.

The original national files each contain 42,358 rows, 40,426 distinct ZIPs, and 1,839 ZIPs with more than one row. In FY2026, 1,838 of those ZIPs have a different lodging or Meals value in at least one column. The FY2027 count is 1,832. These counts describe source records. They do not estimate the frequency of ambiguous user questions. [Official GSA downloads](https://www.gsa.gov/travel/per-diem-rates/per-diem-rate-files) · [Full native counts](provenance/complete-multiplicity.json)

The evaluation retains all original rows for 78 ZIPs in both editions, totaling 102 data rows per edition. Those 78 identifiers, including all distractors, are disjoint from the earlier five-file native transfer study. Selection used a prespecified hash order and source-native conditions. The questions, 21 required facts and all 51 exact source spans were fixed independently of retrieval output. [Selection protocol](provenance/sampling.md) · [Source and question validation](evaluation/validation.json)

## Replay the source checks

Use the original zip26.xlsx and zip27.xlsx files from the [native transfer download recipe](../native-travel/README.md). The full five-file originals directory is also accepted. Run the following command from the repository root.

~~~sh
.venv/bin/python demo/source_context/libraries/zip-collisions/provenance/verify_sources.py \
  --originals /path/to/gsa-originals
~~~

The verifier checks original file hashes, groups all raw worksheet XML rows by ZIP, rederives the complete competing values and named conditions for each question, checks the nationwide duplicate census, and regenerates the sampled snapshots and every published native coordinate.

An additional full-library exact-key replay queried all 80,852 scoped (ZIP, fiscal year) keys, 40,426 unrestricted ZIP keys and every matching original row, including all five ZIPs that span eight rows across both editions. It measured warm local lookup including field/column binding separately from native model latency. Complete-data exact lookup audit · [Actual MCP panel protocol](../../native-collision-protocol.md)

## Actual model tool use

Each of the two model tiers answered all 16 questions once per interface using its own fresh Codex MCP session. The stronger reader passed all 16 with ranked rows, complete row families, and row families plus typed lookup. The smaller reader passed 15 with ranked rows, 16 with complete families, and 15 with typed lookup enabled. It supplied all 21 requested facts in every condition. Two extra interpretations cost whole-answer passes. With ranked rows it listed the Standard Rate but excluded it when counting distinct values in the printed Name field. With typed lookup it listed both correct amounts for ZIP 37721 but described both as possible for the trip, which the judges considered a claim about applicability. Native answers, calls and grades · Paired comparisons

The stronger reader used the exact lookup in all 16 sessions where it was offered. The smaller reader used it in 12. Including column-bound fields in that interface increased the average returned packet tokens per answer from 1,035 to 1,698 on the stronger tier and from 539 to 1,422 on the smaller tier. Both the tool and its richer presentation changed together. The ordinary ranked-row reader could issue up to four searches, giving it an opportunity to recover a competing row. These 16 selected questions offered little headroom once the native reader could search again. [Frozen native protocol](../../native-collision-protocol.md)

To verify the actual model-facing packets without calling the model, use the replay command from the repository root.

~~~sh
.venv/bin/python demo/section_discovery/evaluation/run_native_table_panel.py replay \
  --study demo/source_context/libraries/zip-collisions --output records/local-native-mcp-zip-collisions-20261203.json \
  --work /tmp/fli-zip-replay --quota-state /tmp/fli-zip-replay/quota --until 2026-12-03T23:00:00+00:00
~~~
