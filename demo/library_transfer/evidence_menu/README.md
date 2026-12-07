# Let the agent choose several original sources

This local MCP demo gives an agent a priced list of passages and lets it open several together. At ingestion, a model writes short search descriptions for source ranges. The search index combines these descriptions with original text. At question time, a conventional hybrid passage score also contributes to ranking. A pull-down menu in a user interface is optional; the agent can operate the two MCP tools directly.

Use the project environment, local MiniLM encoder and original library from the [main demo](../README.md).

```sh
.venv/bin/python -m demo.library_transfer.evidence_menu.service --corpus demo/library_transfer/fixture/corpus --catalogue records/library-transfer-20261206/catalogue-ingest --presentation description
```

Call `search_options` with a question. It returns up to 18 option IDs, source addresses, token prices and previews. Change the server argument to `--presentation preview` to show a literal excerpt in place of each ingestion description. The paired displays have the same candidates, order, source addresses and per-item preview lengths.

Pass the returned `menu` identifier and a prioritized `choices` array to `open_ranges`. For example, `["O02","O07","O01"]` opens those three advertised ranges, if their combined price fits. The resolver reads the original files and checks their hashes and character offsets. The returned text contains the citable source, including its file and line range. The service permits six successful choices at a combined price of 900 tokens. It also returns rejected IDs, which lets a client distinguish a stale or invalid choice from a successful read.

For a single return, launch the main MCP service with the same catalogue and call `search_library` directly. It takes the first six affordable ranges in rank order and sends originals to the answering model. An explicitly named document restricts the ranking to that file. If the file lacks catalogue entries or the requested budget cannot fit any whole range, the service returns passages and marks the result `passage_fallback`. The trial compares the service-side policy with both agent selection displays and conventional passage readers. [Study design](protocol.md)

```sh
.venv/bin/python -m demo.library_transfer.service --corpus demo/library_transfer/fixture/corpus --strategy ranked_ranges --catalogue records/library-transfer-20261206/catalogue-ingest
```

The recorded comparison uses one forced selection from a separate, included Luna session. The application dispatches that argument to the MCP resolver. Both answering models then receive just the selected originals. The experiment charges the full selector call to each hypothetical answering deployment.

## What happened on two unfamiliar libraries?

The independent tests used 143 files across two libraries and 64 standalone questions. Source reviewers identified a complete supporting passage or combination of passages for 63 questions. Returning the ranked excerpts directly supplied a complete proof on 41. Searching the exact same excerpt boundaries without the indexing descriptions supplied 35. Ordinary short-and-long passages given the same per-question token cap supplied 38. Allowing the ordinary reader its full 900-token budget supplied 42. The description reader returned about 671 tokens per question on average. [Frozen source results and both budget comparisons](../../../records/library-transfer-20261206/ingestion-description-transfer.md)

Three of the six gains over the same excerpts without descriptions occurred in encyclopedia questions, two in fiction and one in a research paper. The 63 questions formed 45 groups after joining questions that shared a known source file. Fiction and encyclopedia questions supplied 48 of the 63. Source-family and shared-document sensitivity · [Four questions showing what changed](../../../records/library-transfer-20261206/ingestion-ranked-examples.md)

## Reproduce the blind answer comparison

The ranked-reader confirmation uses the recorded U1 catalogues, packets and verified model receipts. The first command uses the included Codex account for missing answers and reviews, subject to the experiment’s quota guard. It resumes from saved receipts and verifies the frozen input before running. The second command uses local files to calculate accuracy, elapsed time, provider usage and the query volume needed to repay catalogue creation. Rerunning it after the ordinary comparison stages finish includes those additional arms.

```sh
.venv/bin/python -m demo.library_transfer.evidence_menu.core u1 finish --workers 3
.venv/bin/python -m demo.library_transfer.evidence_menu.core_costs u1
```

On U1, Luna gave 17 fully supported answers with either description ranking or token-matched ordinary passages. Sol gave 24 with description ranking and 21 with the matched passages, out of 29 questions. At its full budget the simple passage reader scored 18 on Luna and 22 on Sol. The difference against that baseline was 1.7 percentage points pooled, with a 95% interval from −10.0 to +13.3 points when resampling the 21 original sources. The result did not meet the frozen condition for spending quota on a second native panel. [Verified seven-arm comparison](../../../records/library-transfer-20261206/ingestion-ranked-answer-confirmation-u1-7-arms.md) · Source-clustered comparisons · Second-panel decision

Show a recorded question, both answers, their blind support decisions and the original passages entirely locally.

```sh
.venv/bin/python -m demo.library_transfer.show_case --stage menu-core-u1 --question encyclopedia-002cd31895f769 --model sol --arms ranked_with_notes multiscale_at_ranked_tokens --evidence
```
