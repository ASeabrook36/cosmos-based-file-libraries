# Did exact calendar hints improve the theatre answers?

On twelve questions, **the smaller reader gave the right facts on 12/12 with exact calendar hints, 11/12 with year hints, and 11/12 with ordinary passages. All three methods scored 11/12 for fully supported answers.** Each score represents one fresh first answer per question and condition. This sample shows two specific reading mistakes and one citation penalty. It does not establish a general accuracy improvement. Full answers and blind grades

| Each condition answered the same twelve questions | Original passages | Year hints | Exact calendar hints |
| --- | ---: | ---: | ---: |
| Complete factual answer | 11 | 11 | **12** |
| Complete answer with accepted source support | 11 | 11 | 11 |
| Correct abstentions on dates absent from the workbook | 3/3 | 3/3 | 3/3 |
| Positive answers that got the fact right and cited the original header rows and data row | 8/9 | 6/9 | 6/9 |
| Visible evidence tokens across twelve answers | 9,324 | 16,148 | 12,951 |
| Provider input tokens across twelve answers | 138,482 | 145,676 | 142,332 |
| Input tokens outside the provider cache | 33,778 | 36,236 | 41,212 |
| Median answer-session seconds | 5.22 | 5.90 | 5.16 |

**Where the facts changed.** For the year ending March 1, 2024, the worksheet prints a decrease of two tickets in E7. The year hints omitted E7 and highlighted seven other cells, including C7, the single-day attendance of 318. That reader reported an increase of 318. The precise hints included E7 and its corresponding percentage, and the reader reported the correct decrease. Ordinary passages also got this question right. For the March 1 to April 1, 2024 interval, L7 gives an increase of 55. The passage-only reader called it a decrease of 55. Both hint conditions got the sign right. All three methods had the complete original data row available. [Source workbook](attendance.xlsx) · Physical-cell and per-question audit

**Where the citation changed the score.** On P04, the year and precise readers both answered 307 for March 4 and cited only the data row, line 7. The two precise-condition reviewers rejected the source support because lines 3 and 4 identify what column O measures and when. The year-condition reviewers split, and the adjudicator accepted it. Both groups of judges saw the same underlying source excerpts without the hint metadata. One precise P11 answer used a similar row-only citation for its quantities, and its adjudicator accepted it. A mechanical header-plus-row check makes that distinction explicit. The longer ordinary passage often covers all three lines with one citation. Blind-review and citation audit

The exact-date matcher highlighted all ten requested physical cells across the nine positive questions. Its fourteen offered cells all belonged to the requested dates or intervals. Four were percentages next to the requested ticket changes. Year matching offered 86 hints, of which 76 lay outside the predeclared permitted coordinates. The original evidence and its order were identical between these two methods after removing their hint fields. Exact dates reduced visible evidence tokens by about 20% versus year hints, while passage-only used the fewest. Cache variation increased the exact-date condition’s uncached provider input. These concurrent local-library answer sessions do not estimate serial latency or Azure charges. [Source-only transfer study](README.md)

All 36 scheduled first answers completed. The two independent blind reviews per answer and two adjudications also completed, for 110 successful physical Codex sessions with zero transport failures. The last provider event completed at 17:33:34 Eastern on December 3, 2026. The shared account meter reported 68% at both ends of the run. The 70% per-launch gate, key-stripped environment and ChatGPT login applied to answers and reviews. Azure spend was zero. [Protocol](answer-protocol.md) · Verified receipt counts

## Reproduce the public checks without a model

From the repository root, use new scratch paths for the two local directories. These commands rebuild the sealed search packets, check the published record and verify the physical-cell and citation audit.

```sh
.venv/bin/python demo/section_discovery/evaluation/run_period_answers.py freeze \
  --work /tmp/theatre-packet-check --quota-state /tmp/theatre-packet-check-quota
.venv/bin/python demo/section_discovery/evaluation/run_period_answers.py replay \
  --work /tmp/theatre-packet-check --quota-state /tmp/theatre-packet-check-quota
.venv/bin/python demo/section_discovery/evaluation/audit_period_answers.py \
  --output /tmp/theatre-answer-audit.json
```

The published scorecard retains the complete answers, original source citations, strict grades, usage and implementation fingerprints. The audit's optional `--work` additionally verifies the private raw sessions when those receipts are available.
