# Finding two travel rates for one ZIP

The FY2023 federal travel workbook lists two June lodging amounts for ZIP 68046. The Standard Rate row gives **$98** and the Omaha row gives **$110**. A single verbatim search missed both relevant source rows in all six combinations of reader and model. When an actual assistant could make up to four successful calls, both model tiers recovered the complete answer under each of the three tested interfaces. [Independent review of native cells B30158:P30159](historical-workbook-question-review.md)

| Native interface | Smaller reader | Stronger reader |
|---|---|---|
| Passage search | Search again with ZIP, edition and Omaha. Both rows appeared on call 3. | Search again for just `68046`. Both rows appeared on call 2. |
| Optional library tools | Look up ZIP, value and year; remove a guessed table label after the first attempt. Both rows appeared on call 3. | Remove the guessed table name `zip23.xlsx.md` and repeat the exact lookup. Both rows appeared on call 3. |
| Tabular opening with the same optional tools | Look up field `zip`, value `68046` and fiscal year 2023. Both rows appeared on call 2. | Remove the guessed table name and repeat the exact lookup. Both rows appeared on call 3. |

Three of the four exact-lookup sessions received the error “Unknown or stale table reference” on their first try. The smaller optional-library agent had supplied `table="ZIP"`. Both stronger agents supplied `table="zip23.xlsx.md"`. Retrying with field `zip`, value `68046` and fiscal year `2023` identified two matching original records. Reformulating a passage query could also surface both records. After a typed call used an unsupported table identifier, the remaining call allowance gave the agents time to retry with the fiscal year and printed field. The earlier fixed-evidence study had twelve failed attempts at this same question across both models, three opening methods and two repetitions. Frozen one-search scorecard

## Sources and replay

The complete official inputs are the GSA FY2021 and FY2022 master schedules, and the FY2022 and FY2023 ZIP worksheets. The four original SHA-256 digests and public download addresses are printed in the frozen inventory. The source review rescanned all 86,548 populated physical rows and checked 15 requested positive facts and two scoped abstentions. [Publisher inventory](public_rates/edition_transfer/provenance/originals.json) · [Workbook reconstruction and independent XML check](public_rates/edition_transfer/README.md)

Each genuine native session starts with the same verbatim question and can make up to four successful MCP calls. The optional library and enhanced tabular arms publish the same tool descriptions. Reviewers grade the original answer text against the original source rows obtained by that session. These are previously consumed questions. The earlier fixed-packet and later native designs also differ in their prompts, optional actions, and number of attempts. [Native protocol](native-historical-gsa-protocol.md)

The first 24 answers were captured before an execution issue appeared during local verification. SQLite connections must be used on their creating thread. A separately hashed adapter pinned packet verification to a dedicated thread and replayed all 50 original packets before resuming. The study retained the prior answers and six existing judge calls. [Execution amendment](native-historical-gsa-replay-amendment.md)

## Results across all twelve cases

The stronger passage reader often found the right source by rewriting its question. The smaller reader benefited more from receiving the workbook row, fiscal edition and heading at the outset. The tabular opening contained all annotated source rows for nine of ten answerable questions on both models. E06 was the tenth, recovered on a subsequent lookup. Passage search supplied all annotated rows in only two openings. Later calls raised that to three questions for the smaller reader and nine for the stronger reader. An alternative valid source range can also substantiate an answer, so those mechanical source counts differ from the semantic grades. 72 native sessions and verified source packets · Evidence acquisition and abstention details

| Reader | Interface | Fully supported | All requested facts correct | Tool attempts | Provider input tokens | Median elapsed |
|---|---|---:|---:|---:|---:|---:|
| Smaller | Passages | 7/12 | 7/12 | 26 | 742,054 | 11.89 s |
| Smaller | Optional library | 8/12 | 10/12 | 24 | 813,555 | 12.10 s |
| Smaller | Tabular | 11/12 | 12/12 | 16 | 674,597 | 10.46 s |
| Stronger | Passages | 12/12 | 12/12 | 36 | 880,568 | 14.20 s |
| Stronger | Optional library | 11/12 | 11/12 | 35 | 1,078,559 | 17.40 s |
| Stronger | Tabular | 12/12 | 12/12 | 28 | 962,097 | 14.89 s |

The smaller passage reader correctly declined to infer a locality from a voucher number but invented a 5% Worcester hotel tax. Both richer interfaces correctly declined to give a tax rate. On the voucher question they correctly declined to map a voucher to a ZIP, then added an unsupported statement about the absence of an identifier. The tabular interface lost its only smaller-reader point on that extra assertion. The stronger reader fully supported both abstentions under all three interfaces. In the earlier fixed-packet experiment the smaller passage reader passed both questions on both attempts, whereas the fixed tabular reader failed both tax attempts. Native autonomy helped on the missing tax field in one condition and introduced an error in another.

The published record includes the original source-packet fingerprints, tool-call arguments, reader answers and blind grader receipts. A separate replay matched all 155 successful packets to the original source text. All 144 independent judge completions had matching prompt, schema, reply and event hashes, with no provider retries. A final offline rebuild reproduced the published scorecard byte-for-byte. A second verifier compared 550 native source excerpts and 914 excerpts presented to blind judges with the original documents, and checked all 216 unique reader and judge sessions. Independent replay certificate The original-source review independently reproduced the same archived SHA-256 digest. Timings and provider input totals include native client overhead and cached tokens. Each model and interface had one session per question.

After rebuilding the four-file library using the linked source inventory, the following offline commands replay the native record and print the duplicate-row and abstention analysis.

```sh
python demo/section_discovery/evaluation/run_historical_replay_worker.py replay \
  --library /path/to/library --work /tmp/historical-gsa-replay \
  --quota-state /tmp/historical-gsa-replay/quota \
  --output records/local-native-historical-gsa-mcp-20261203.json \
  --until 2026-12-03T22:42:00+00:00
python demo/source_context/evaluation/analyze_historical_native.py
```
