# What the existing project chunker already does

The current project parser recognizes Markdown sections during ingestion. Its default chunker repeats the current heading above each chunk, aims for 500 tokens and overlaps up to 50 tokens of whole sentences. The comparison uses those actual functions. Local hybrid search ranks the resulting strings and returns up to 900 tokens including citations. One version takes the next best-ranked chunk. The other also opens the better-scoring immediately adjacent chunk in the same file after each hit. Both use identical file scope and question wording to the original reader trials. [Production extraction](../../../src/fli/extraction.py) · [Production chunking](../../../src/fli/chunking.py) · [Frozen comparison rules](protocol.md)

Independent replays confirmed the exact chunk strings, heading and order for all 2,480 chunks across 209 file instances in both the working tree and commit `8044a97f6688`. The working tree also contained DOCX changes. They did not change any Markdown chunk in these five panels. The scope covers archival Markdown projections of the tested documents. It does not measure deployed the library, other raw file formats, Azure embeddings or Azure latency. Local passage and section alternatives use the same lexical and dense rank combination. [Control implementation](engine.py) · [Independent replay](verify.py)

## Complete source evidence available to the reader

Each number counts questions for which the opening packet contains every substantive character of at least one known full proof. The evaluator applies identical rules across arms. It ignores Markdown heading decoration and quotation marks discarded at the existing parser's sentence boundaries. It preserves words, digits, units, mathematical signs and all other punctuation. A missing reference key stays outside the scorable count. Native answer grading is separate.

| Library | Scorable / all | Current 500 | Current 500 + adjacent | Flat 190 | Nearby | Structure | Raw 425 + adjacent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Authored mixed development | 36 / 36 | 25 | 25 | 24 | 24 | 32 | — |
| Authored mixed title-free | 34 / 34 | 26 | 25 | 27 | 27 | 25 | — |
| Public named-file C | 36 / 48 | 22 | 20 | 23 | 26 | 19 | — |
| Public title-free U1 | 28 / 29 | 16 | 16 | 17 | 18 | 13 | 20 |
| Public title-free U2 | 35 / 35 | 20 | 19 | 22 | 22 | 17 | 22 |

On the two independent public title-free samples, 42 of 63 scorable openings contained complete known evidence with wide neighboring passages, compared with 36 under the existing project chunker. Eight individual questions gained that evidence and two lost it. The 95% source-cluster bootstrap interval for the percentage-point improvement was 0 to 20.3. Ordinary nearby passages won six and lost two. Their interval was −1.7 to 14.8 points. Structure alone won five and lost eleven. The trials count one additional question without a reliable full source key in every whole-panel denominator.

The initial literal comparison counted only 12 of 34 complete packets for the project chunker on the authored mixed title-free sample. Even combining all chunks in its index can reproduce every punctuation mark on only 14 of the 34 keys. Fourteen of the 20 missing exact proofs lack only the markup hashes preceding a heading. Accounting for those formatting differences brings the observed result to 26 of 34. Answer receipts and independent graders can directly test whether the differences that remain matter to a reader. [Strict projection check](representability.py) · [Same normalization for every arm](format_coverage.py)

## Which size to try

Keeping the immediate-neighbor policy and reducing the actual production target from 500 to 425 exposed complete known evidence on 147 of 205 scorable questions, compared with 132 at 500. There were 19 gains and four losses across six libraries. On the two public title-free sets, the change yielded eight gains and one loss, from 35 to 42 of 63. A strong ordinary 425-token neighboring-passage control also achieved 42 of 63. These figures measure source exposure. The native answer study evaluates whether the models can turn that extra evidence into better-supported answers. [Paired size results](../../../records/library-transfer-20261206/current-v1-size-study/readout.md) · [Native outcomes and full usage](../../../records/library-transfer-20261206/current-v1-size-study/native-readout.md)

The best size depended on the reading allowance and the sample. Across all six libraries, 425 ranked first for nearby retrieval at four of five allowances, and 190 ranked first at 650. On the two standalone public libraries, 190 led at both 450 and 650, then 425 led at 900, 1,250 and 1,800. Selecting the available size nearest half the allowance reduced mean exposure by 2.24 percentage points compared with keeping 425 across the five allowances. Serving a question-centered excerpt of each originally ranked 500-token chunk recovered 133 complete proofs at 900 tokens, compared with 123 for a leading excerpt, 132 for unmodified 500-sized chunks and 147 with an actual 425-sized reindex. [Budget and crop results](../../../records/library-transfer-20261206/current-v1-size-study/crossover/readout.md)

Across the six persisted local indexes, changing 500 to 425 increased vector file bytes by 12.0% and total lexical, vector and source-presentation bytes by 0.61%. Including a real query embedding, the median of 460 warmed query observations per setting was 9.07 ms at 500 and 9.97 ms at 425. Across 18 fresh processes per setting, median first indexed query time was 333 and 338 ms. These measurements identify storage and latency tradeoffs on this host. They do not price a Cosmos deployment. [Measured storage and timings](../../../records/library-transfer-20261206/current-v1-size-study/physical-readout.md)

## Reproduction

The study uses the installed Python environment, cached local MiniLM encoder and recorded benchmark inputs. These commands reproduce sources and packets without calling a model.

```sh
.venv/bin/python -m demo.library_transfer.current_baseline.trial primary unscoped scope-c u1 u2
.venv/bin/python -m demo.library_transfer.current_baseline.verify primary unscoped scope-c u1 u2
.venv/bin/python -m demo.library_transfer.current_baseline.representability
.venv/bin/python -m demo.library_transfer.current_baseline.format_coverage
.venv/bin/pytest -q demo/library_transfer/current_baseline/test_engine.py
```

The existing answer study stores model receipts and a majority decision from blinded grading in the corresponding `current-v1-*` stage. The separate parameter trial changes only target width and overlap in the same chunker. [Chunk-size comparison plan](size-protocol.md)
