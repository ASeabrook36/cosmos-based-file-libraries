# What does a learned search vocabulary add to document headings?

Across two standalone mixed libraries, expanding a passage's vocabulary and looking up its separately encoded original heading path recovered complete evidence in 43/63 questions with verifiable source coordinates. The same passage scorer without the heading field recovered 43/63. Rotating existing headings to other passages in the same file recovered 43/63. The registered promotion gate failed.

Across 327 distinct files and 152 original questions, the actual heading changed 43 packets and changed zero complete-evidence outcomes against plain expansion. Plain sparse search itself offered a speed trade-off. In matched warmed measurements it returned nearby evidence in a median of 0.7–1.9 milliseconds across five libraries, compared with 5.9–15.5 milliseconds for ordinary hybrid search. The standalone source results moved in opposite directions on U1 and U2.

The compiler preserves each original passage and computes weights on a shared vocabulary of words and word pieces. It can learn a search term absent from the passage. We indexed the closest enclosing heading path separately once per distinct path. A query whose words score highly against a path can raise the score of its passage by at most one quarter. The model grants no heading bonus when the path is empty. Only the original source text and coordinates appear in a retrieved answer packet. [Published OpenSearch model and training data](https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-doc-v3-gte)

Earlier work already tested feeding headings and table headers directly to this encoder with each passage. Eight earlier whole-library expansion settings reproduced byte-for-byte for every U1/U2 question. This study adds the separately indexed field, a literal heading control, same-file displaced paths, two scopes, additional original public files and a printed-versus-inferred word comparison. [Earlier experiment](../../demo/library_transfer/sparse_intake/protocol.md)

## Complete original evidence returned

The paper, fiction, finance, reference and government files in U1/U2 compete within their full libraries. IBM questions search each 72-file technical-support library. The named public set uses the original active-file setting across privacy policies, agency pages and contract hypotheses. U1/U2 accept every sealed sufficient alternative. IBM requires every word of its original answer span. The 40-file public set measures every locatable annotated passage. Its relevance annotations can exceed or omit material needed for a complete answer. These are distinct source-retrieval endpoints.

| Reader | U1 | U2 | TechA | TechB | Public40 |
| --- | --- | --- | --- | --- | --- |
| Ordinary passages | 17 | 22 | 17 | 20 | 19 |
| Ordinary + nearby | 18 | 22 | 15 | 19 | 19 |
| 425-token passages | 19 | 23 | 16 | 19 | 19 |
| 425 + adjacent passage | 20 | 22 | 13 | 18 | 20 |
| Learned passage only | 19 | 24 | 16 | 18 | 17 |
| Learned passage + nearby | 23 | 19 | 16 | 20 | 18 |
| Hybrid + learned passage + nearby | 21 | 22 | 16 | 19 | 19 |
| Heading and body jointly encoded + nearby | 21 | 22 | 16 | 19 | 19 |
| Separate literal path + nearby | 21 | 22 | 16 | 19 | 19 |
| Separate learned path displaced + nearby | 21 | 22 | 16 | 20 | 18 |
| Separate learned path + nearby | 21 | 22 | 16 | 19 | 19 |
| Scorable / all | 28 / 29 | 35 / 35 | 24 / 24 | 24 / 24 | 30 / 40 |

Every reading uses at most 900 tokens including citations. The 190-token controls add two original source atoms on each side. The wider baseline opens a complete adjacent 425-token passage when it fits. The comparison includes all source files and every original question, including those whose original annotation cannot be located. A filename supplied by a benchmark is used only in active-file sensitivity and the original named-file public task.

### Paired changes and scope sensitivity

| Panel | Search scope | Found | Gained / lost vs plain | Packets changed vs plain | 95% file-cluster difference, pp | Gained / lost vs displaced |
| --- | --- | --- | --- | --- | --- | --- |
| U1 | library | 21 | 0 / 0 | 4 | +0.0 to +0.0 | 0 / 0 |
| U1 | activeFile | 22 | 0 / 0 | 1 | +0.0 to +0.0 | 0 / 0 |
| U2 | library | 22 | 0 / 0 | 6 | +0.0 to +0.0 | 0 / 0 |
| U2 | activeFile | 22 | 0 / 0 | 3 | +0.0 to +0.0 | 0 / 0 |
| TechA | library | 16 | 0 / 0 | 11 | +0.0 to +0.0 | 0 / 0 |
| TechA | activeFile | 22 | 1 / 0 | 7 | +0.0 to +12.5 | 1 / 0 |
| TechB | library | 19 | 0 / 0 | 12 | +0.0 to +0.0 | 0 / 1 |
| TechB | activeFile | 22 | 0 / 1 | 13 | -12.5 to +0.0 | 1 / 1 |
| Public40 | library | 12 | 1 / 0 | 17 | +0.0 to +10.0 | 1 / 0 |
| Public40 | activeFile | 19 | 0 / 0 | 10 | +0.0 to +0.0 | 1 / 0 |

The same named-file and library-wide searches were run for every arm. The original U1/U2 source authors screened for standalone scope. Public40 questions can depend on the supplied file, especially recurring contractual hypotheses. A frozen model may have seen related benchmark content during training. No query or reference answer entered source compilation. [All method, genre and scope counts](learned-sparse-fields/summary.json)

## Which words did the model contribute?

This retrospective ablation splits learned postings by whether the original input contains the word piece. Both parts preserve exactly the original learned weights. We checked that the two sparse scores sum back to the full score for every passage on every original question. Every full-search evidence packet reproduced exactly under both scopes. The printed-only arm measures learned weighting of existing tokens. The inferred-only arm measures the vocabulary absent from the indexed title and passage. These subword coordinates can reflect morphology, spelling or meaning.

| Body retrieval + nearby | U1 | U2 | TechA | TechB | Public40 |
| --- | --- | --- | --- | --- | --- |
| printedNear | 20 | 19 | 16 | 19 | 17 |
| inferredNear | 1 | 3 | 2 | 5 | 15 |
| sparseNear | 23 | 19 | 16 | 20 | 18 |
| printedFusionNear | 20 | 22 | 14 | 20 | 17 |
| inferredFusionNear | 5 | 7 | 5 | 6 | 17 |
| plainFusionNear | 21 | 22 | 16 | 19 | 19 |

## Index size, installation and query cost

The document encoder has 133 million parameters. Its pinned local ONNX model occupies 618.0 MiB. Sparse-only online retrieval tokenizes the question and sums postings using the published fixed word weights. Fused arms also run the ordinary MiniLM query encoder and lexical search. Dense and sparse search both return the same original ranges. A literal heading field needs tokenization alone.

| Panel | Files | Passages | With path / shifted | Distinct paths | Terms per body | Terms absent from input | Body MiB | Added field + map KiB | Joint body/path MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | 72 | 1782 | 699 / 695 | 265 | 244 | 75% | 3.45 | 318.4 | 3.43 |
| U2 | 71 | 1956 | 585 / 573 | 216 | 260 | 77% | 4.02 | 266.8 | 4.00 |
| TechA | 72 | 489 | 486 / 258 | 38 | 213 | 73% | 0.83 | 44.9 | 0.84 |
| TechB | 72 | 532 | 530 / 279 | 36 | 211 | 75% | 0.89 | 40.8 | 0.89 |
| Public40 | 40 | 653 | 120 / 114 | 86 | 245 | 76% | 1.28 | 107.9 | 1.27 |

Index bytes include the stored term IDs, offsets, source row IDs, FP32 weights and array headers. The field column includes a four-byte path reference for every passage. Raw source bytes, the ordinary hybrid index and process memory are outside these incremental numbers. Distinct learned paths share the same representation across files but a returned passage always retains its own original source identity.

| Panel | Body build s (new) | Path build s (new) | Concatenated build s (new) | Ordinary ms | Sparse-only ms | Plain fusion ms | Learned path ms | Mean learned-path evidence tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | 1.1 (0) | 21.4 (265) | 0.9 (0) | 14.7 | 3.4 | 15.3 | 13.9 | 889 |
| U2 | 1.0 (0) | 22.6 (216) | 1.2 (0) | 17.4 | 3.3 | 16.8 | 15.2 | 889 |
| TechA | 203.8 (489) | 2.1 (38) | 146.6 (488) | 20.1 | 3.8 | 22.0 | 22.2 | 888 |
| TechB | 122.5 (532) | 0.5 (36) | 43.0 (530) | 7.0 | 1.6 | 6.9 | 6.9 | 887 |
| Public40 | 199.7 (653) | 2.1 (86) | 17.7 (120) | 5.1 | 1.1 | 5.0 | 4.7 | 818 |

Build times include local document encoding when the exact input was missing from the memo, IPC and cached input returns. They exclude ordinary source parsing and query answering. The path times are complete additional builds. On U1/U2 the older trial already had every body and concatenation embedding. To estimate cold ingestion, each standalone panel separately encoded 16 deterministic distinct inputs of each type into a new empty cache. The time estimates scale their mean to the full number of distinct inputs. The actual sample times, input hashes and model load times are retained. Query medians include question tokenization, applicable encoder and lookup, fusion and source rendering. Named-file sparse lookup scans the shared compressed postings then restricts to the file, while the dense and lexical baseline uses its own file-local index. The prototype uses a shared development Mac.

U1 estimated cold body / jointly contextualized body / separate heading builds were 770 / 791 / 25 seconds.

U2 estimated cold body / jointly contextualized body / separate heading builds were 936 / 856 / 15 seconds.

## Interpretation

The primary question is whether knowing an enclosing heading improves the source packet beyond what ordinary learned expansion can achieve on its own. The transfer and displacement controls are essential because general vocabulary expansion can change scores even when a heading points to the wrong place. A shifted path can remain unchanged within a file with a single large section. The input and outcome counts report both limitations. Evidence-location success does not measure fully supported answer accuracy or agent inference cost. The source-retrieval gate controls any later answer experiment.

[Original protocol](../../demo/library_transfer/sparse_fields/protocol.md) · [Printed-word ablation protocol](../../demo/library_transfer/sparse_fields/word-ablation.md) · [All sealed comparisons](learned-sparse-fields/summary.json) · Cold encoding measurements

## Exploratory section vocabularies

The previous test indexed heading words. This supplementary test used the learned vocabulary of every passage inside an actual source section. It averaged the weights and kept the strongest 128 terms per section. It preserved the ordinary first hit and opened up to two other sections corroborated by the top 24 ordinary fused results. A control moved the section boundaries half a file and recomputed the profiles. Another kept only printed words with their learned weights. The diversity control picked successive distinct original sections using the unchanged passage score.

| Panel | Plain + nearby | Body profile | Printed profile | Shifted boundaries | Diversity only | Gained / lost vs plain | Changed packets | Additional profile KiB | Build s | Extra query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | 21 | 21 | 21 | 19 | 21 | 0 / 0 | 10 | 170.5 | 0.10 | 0.10 |
| U2 | 22 | 20 | 19 | 21 | 19 | 0 / 2 | 13 | 151.2 | 0.24 | 0.10 |
| TechA | 16 | 12 | 12 | 13 | 15 | 0 / 4 | 24 | 95.7 | 0.09 | 0.27 |
| TechB | 19 | 18 | 18 | 15 | 18 | 1 / 2 | 23 | 93.0 | 0.19 | 0.19 |
| Public40 | 19 | 18 | 18 | 18 | 18 | 0 / 1 | 5 | 29.0 | 0.07 | 0.06 |

Across these panels the section-body reader changed 75 of 152 openings. It recovered complete evidence on 1 additional case and lost 9 compared with plain fusion (source-clustered difference interval -10.3 to -1.5 percentage points). This exploratory comparison reused learned passage weights and required no new document encoding. The outcome combines different original reference tasks. Each panel and family is reported separately in the receipts. [Development protocol](../../demo/library_transfer/sparse_fields/section-supplement.md) · Section and word-serving comparisons

## Actual search without loading the document encoder

The standalone sparse reader loaded only the tokenizer and published query weights (1.53 MiB, 0.12 seconds startup). The actual serving test used a directory containing only those two assets. Neither the sparse query process nor its search algorithm loads the document encoder. Each reported ordinary lookup ran the actual MiniLM query encoder. Both readers verified original file bytes again before returning a citation.

All 3,648 true lookups across 152 original questions reproduced their corresponding complete frozen packets byte-for-byte. The timing comparison alternated order for three repeats, both reading modes and both scopes after warmup. The table shows nearby readings in each original task setting. The ordinary and sparse methods can return different evidence. Accuracy and source-build costs above determine whether the quicker lookup is acceptable.

| Panel | Ordinary p50 / p95 ms | Sparse p50 / p95 ms | Median paired saving ms | Sparse faster / trials |
| --- | --- | --- | --- | --- |
| U1 | 8.8 / 17.3 | 1.2 / 4.9 | 7.5 | 85 / 87 |
| U2 | 9.7 / 22.7 | 1.1 / 3.7 | 7.8 | 105 / 105 |
| TechA | 15.5 / 82.0 | 1.9 / 5.1 | 13.5 | 72 / 72 |
| TechB | 14.1 / 71.6 | 1.8 / 4.9 | 12.3 | 72 / 72 |
| Public40 | 5.9 / 12.1 | 0.7 / 4.6 | 5.0 | 120 / 120 |

Raw alternated timings and setup receipts · [Local query-only reader](../../demo/library_transfer/sparse_fields/README.md)

The sparse nearby reader recovered every designated source in 96/141 scorable cases, compared with 93 for ordinary nearby search. It gained 11 cases and lost 8. The file-cluster interval for the change was -3.7 to +8.0 percentage points across the different reference tasks. U1 gained five and U2 lost three. This evidence supports a speed option that can be measured on a new library. It provides no general accuracy or answer-token saving. Paired retrieval changes
