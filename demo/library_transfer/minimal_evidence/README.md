# Character-level evidence audit of the mixed library

The primary evaluation key identifies the specific source characters that establish a claim, including units, time periods, table headings, actor identity and exceptions. Its 81 intervals support 49 of the original 52 facts, or 34 of the original 36 questions in full. An interval uses the original file name, one-based line number, and zero-based Python Unicode character offsets with an exclusive end. Each interval also includes its verbatim quote.

[Strict key](gold.json) · [Question-level composition](question-composite.json) · [Source-only decisions](decisions.json) · [Final hashes](lock.json)

The strict key uses only the lines originally authorized for the **individual fact**. Three facts could not be established from their own original lines.

| Fact | What's missing from its original witnesses |
|---|---|
| F03, first claim | The umbrella passage uses an unnamed “him.” A second passage in the same question names Miss Taylor and Mr. Weston as the couple. |
| I03, first claim | The Greenfield tornado’s lines give its length; the comparison also needs the other tornado’s length. |
| I03, second claim | The northwest Adams County tornado’s lines give its width; the comparison also needs Greenfield’s width. |

The supplementary key combines lines that were already authorized elsewhere in the *same question* for those three claims. All 36 questions and 52 facts then have a reviewed witness. The complete supplementary key has 59 accepted alternative witness sets totaling 12,225 characters. The original 61 whole-line witness sets total 30,993 characters. Median characters per choice fell from 360 to 191. The keys do not assert that each surviving set is the shortest logically possible proof. Other unenumerated source evidence may support an answer.

## Independent review

The source author selected intervals from the archived text. That author had previously seen development results for this library. No retrieval packet was consulted while selecting or repairing intervals. The second reviewer ran independently in eight native GPT-6.2-Sol sessions. It saw the question, target claim and candidate source spans, including coordinates for table layout. No reader names, packets, answers or results entered its prompts. A session never contained two cases for the same question. The reviewer rejected eight of the 61 initial alternatives. Two new independent sessions approved six repaired cases. Two original alternative explanations remained excluded. A separate-server statement did not establish the claimed separate database, and one inflation alternative did not identify the leading contributor in both indices.

All ten reviewer sessions replay against their original prompt and schema hashes. The strict and composed key hashes remained identical when fixing a tuple/list serialization mismatch in the offline replay command. The pre-replay-check manifest is preserved for provenance. The original fixture and its frozen whole-line key were never altered.

## Using the keys

The scorer reads a saved array of packets, checks source hashes and original character offsets, and counts a fact only when the union of its returned characters covers every interval of at least one approved choice. Separate pieces can meet across whitespace, but omitting substantive intervening text does not credit the whole interval. Missing labels produce a null whole-question result and must be reported with their denominator. The keys and review decisions belong outside the retrieval index and answering context.

```sh
.venv/bin/python -m demo.library_transfer.minimal_evidence.finalize --verify
.venv/bin/python -m demo.library_transfer.minimal_evidence.review verify
.venv/bin/python -m demo.library_transfer.minimal_evidence.review verify \
  --proposal demo/library_transfer/minimal_evidence/revision.json \
  --only-changed-from demo/library_transfer/minimal_evidence/proposal.json
.venv/bin/python -m demo.library_transfer.minimal_evidence.exposure \
  --key demo/library_transfer/minimal_evidence/gold.json \
  --packets records/library-transfer-20261206/reader-packets.json \
  --corpus demo/library_transfer/fixture/corpus --output /tmp/strict-minimal-exposure.json
```
