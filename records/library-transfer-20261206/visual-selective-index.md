# Which pages need a visual search index?

Across the mixed library of 1,696 pages, ordinary OCR passage search found every cited page in the first five results for 147/288 questions with physical page references. Indexing every page visually recovered 162. Selecting by sparse native text recovered 150 using 35.1% of the full visual index. Adding large printed images recovered 150 using 36.8%.

The original 322 human questions searched all 28 PDFs and 96 one-page scans together. The primary rule indexed original raster pages and PDF pages with fewer than 20 native-text tokens. The secondary rule also indexed PDF pages bearing an embedded image whose estimated printed area covered at least one quarter of the page. Every page retained the same OCR passages. This is a development comparison on the previously studied material. The fixed full-index and ordinary top ten were reproduced for all 322 questions before grading.

## Original page recovery

Counts below give questions with every published evidence page in the top five. Missing or unusable original page keys stay in the total and coverage is scored on the listed scorable questions. Index selections used no original questions or evidence labels.

| Source | Scorable / total | Ordinary | Full | Sparse | Sparse or large image |
| --- | --- | --- | --- | --- | --- |
| all | 288 / 322 | 147 | 162 | 150 | 150 |
| pdf | 192 / 226 | 94 | 105 | 96 | 96 |
| scan | 96 / 96 | 53 | 57 | 54 | 54 |
| A | 143 / 154 | 71 | 81 | 72 | 72 |
| B | 145 / 168 | 76 | 81 | 78 | 78 |
| pdf/A | 95 / 106 | 44 | 53 | 45 | 45 |
| pdf/B | 97 / 120 | 50 | 52 | 51 | 51 |
| scan/A | 48 / 48 | 27 | 28 | 27 | 27 |
| scan/B | 48 / 48 | 26 | 29 | 27 | 27 |

## Equal-size hash controls

Each range covers five fixed hash seeds matching exactly the number of indexed pages, pooled bytes and patch bytes. The format-stratified controls also match the numbers of raster pages and PDF pages. Their original visual encoding seconds can differ. Global and format seed zero were registered for the paired comparison.

### Sparse native text

| Source | Signal-selected | Global seed 0 | Global range | Format seed 0 | Format range |
| --- | --- | --- | --- | --- | --- |
| all | 150 | 148 | 148–152 | 150 | 150–152 |
| pdf | 96 | 94 | 94–97 | 95 | 95–97 |
| scan | 54 | 54 | 53–55 | 55 | 54–55 |
| A | 72 | 69 | 69–72 | 71 | 71–72 |
| B | 78 | 79 | 76–80 | 79 | 78–80 |
| pdf/A | 45 | 43 | 43–45 | 44 | 44–45 |
| pdf/B | 51 | 51 | 50–52 | 51 | 51–52 |
| scan/A | 27 | 26 | 26–27 | 27 | 27–27 |
| scan/B | 27 | 28 | 26–28 | 28 | 27–28 |

| Comparator | Selected gains | Selected losses | Difference, pp | 95% file-cluster interval, pp |
| --- | --- | --- | --- | --- |
| Ordinary OCR passages | 5 | 2 | +1.0 | -0.4 to +2.7 |
| All-page vision | 3 | 15 | -4.2 | -6.8 to -1.7 |
| Sparse native text-global-0 | 5 | 3 | +0.7 | -1.0 to +2.5 |
| Sparse native text-format-0 | 2 | 2 | +0.0 | -1.4 to +1.4 |

### Sparse or large image

| Source | Signal-selected | Global seed 0 | Global range | Format seed 0 | Format range |
| --- | --- | --- | --- | --- | --- |
| all | 150 | 148 | 148–152 | 150 | 150–154 |
| pdf | 96 | 94 | 94–97 | 94 | 94–97 |
| scan | 54 | 54 | 53–55 | 56 | 54–57 |
| A | 72 | 69 | 69–73 | 71 | 71–72 |
| B | 78 | 79 | 77–80 | 79 | 78–82 |
| pdf/A | 45 | 43 | 43–46 | 43 | 43–45 |
| pdf/B | 51 | 51 | 50–52 | 51 | 51–52 |
| scan/A | 27 | 26 | 26–27 | 28 | 27–28 |
| scan/B | 27 | 28 | 26–28 | 28 | 27–30 |

| Comparator | Selected gains | Selected losses | Difference, pp | 95% file-cluster interval, pp |
| --- | --- | --- | --- | --- |
| Ordinary OCR passages | 5 | 2 | +1.0 | -0.4 to +2.7 |
| All-page vision | 3 | 15 | -4.2 | -6.8 to -1.7 |
| Sparse or large image-global-0 | 5 | 3 | +0.7 | -1.0 to +2.5 |
| Sparse or large image-format-0 | 3 | 3 | +0.0 | -1.5 to +1.4 |

## Ingestion and query cost

The counts charge only visual vectors for enabled pages. Original page blobs and ordinary OCR indexes remain common. Reported encoding time is the sum of the original local encoder receipts for exactly those pages. The experiment reused their immutable vectors. Storage counts the FP16 mean vector and original FP16 patch values, excluding the model and source files.

| Index | Source | Pages encoded | Patch MiB | Mean-vector KiB | Original encode seconds |
| --- | --- | --- | --- | --- | --- |
| Ordinary OCR passages | all | 0 | 0.00 | 0.0 | 0.0 |
| Ordinary OCR passages | pdf | 0 | 0.00 | 0.0 | 0.0 |
| Ordinary OCR passages | scan | 0 | 0.00 | 0.0 | 0.0 |
| All-page vision | all | 1696 | 421.18 | 424.0 | 5232.1 |
| All-page vision | pdf | 1600 | 395.87 | 400.0 | 4912.5 |
| All-page vision | scan | 96 | 25.31 | 24.0 | 319.6 |
| Sparse native text | all | 639 | 147.75 | 159.8 | 1923.9 |
| Sparse native text | pdf | 543 | 122.44 | 135.8 | 1604.3 |
| Sparse native text | scan | 96 | 25.31 | 24.0 | 319.6 |
| Sparse or large image | all | 671 | 155.18 | 167.8 | 2017.1 |
| Sparse or large image | pdf | 575 | 129.86 | 143.8 | 1697.4 |
| Sparse or large image | scan | 96 | 25.31 | 24.0 | 319.6 |

Re-extracting native text and tokenizing all 28 PDFs took 8.50 seconds. The independent inspection of embedded image sizes cost another 9.62 seconds. The ordinary OCR pipeline already extracts native text. On these PDFs it attempted OCR on 543 pages and recorded 2877.2 seconds of local rendering and OCR. The raster benchmark supplied original OCR, whose production time is unknown. Building the shared text indexes with a populated encoder cache took 3.1 seconds including the original full-page comparator. The common passage search used 2,568 indexed ranges.

The following query medians combine originally measured OCR query encoding and hybrid ranking with the original visual query encoder time and a newly timed local score for this index. Each named method calculated its own patch similarities. Methods alternated on the same loaded machine. End-to-end totals are per-question sums of these components and exclude answering, network, index load and source rendering.

| Index | Text ms | Visual query ms | Visual rank ms | Mean patch reads | Estimated total ms |
| --- | --- | --- | --- | --- | --- |
| Ordinary OCR passages | 6.1 | 0.0 | 0.0 | 0.0 | 6.1 |
| All-page vision | 6.1 | 21.7 | 9.9 | 60.4 | 38.5 |
| Sparse native text | 6.1 | 21.7 | 5.7 | 38.0 | 34.7 |
| Sparse or large image | 6.1 | 21.7 | 5.3 | 38.2 | 34.6 |
| Sparse native text-global-0 | 6.1 | 21.7 | 5.5 | 38.8 | 34.0 |
| Sparse native text-format-0 | 6.1 | 21.7 | 5.0 | 39.1 | 34.3 |
| Sparse or large image-global-0 | 6.1 | 21.7 | 5.3 | 39.2 | 34.1 |
| Sparse or large image-format-0 | 6.1 | 21.7 | 5.7 | 39.6 | 34.9 |

## Decision

Sparse native text retained 20.0% of the full index's aggregate gain over OCR, used 35.1% of the patch bytes, and missed the registered threshold for independent confirmation. It missed the two-point collection margin.

Sparse or large image retained 20.0% of the full index's aggregate gain over OCR, used 36.8% of the patch bytes, and missed the registered threshold for independent confirmation. It missed the two-point collection margin.

The outcome is recovery of cited page locations. It does not establish fully supported answer accuracy, downstream token cost or independent library generalization. Pages containing raster art can also contain usable text, and pages containing vector art can lack an embedded image. A reference key may omit alternative evidence.

[Preregistered rules](../../demo/library_transfer/visual_selective/protocol.md) · [All retrieval, cost and timing comparisons](visual-selective-index/summary.json) · Per-question ranks · Bound source cues · Selection and ranking seals

## Why did the selective index lose pages?

Among the 15 cases where the full visual index recovered every required page and the sparse index failed, 10 missed at least one unencoded target. The other 5 still assigned visual scores to every missed target. All 4 scan losses had competitors without a visual score move into the top five. For one scan, its OCR rank remained 14 and its visual rank remained 1. Its fused position fell from first to seventh because other pages received their own OCR rank twice. [Original candidate scores for every disagreement](visual-selective-index/disagreements.json)

A separate earlier trial retained visual coverage of every page and recovered 154/288 successful queries with a 32-representative index (6.83 MiB of patch storage). Full-length 8-bit patches retained 162/288 with 213.88 MiB. Both need source image encoding for all 1,696 pages. Selective ingestion avoids encoding 1,057 pages altogether. [Previously frozen compression study](visual-library-search/rankings/mixed/compact-results.json)

## Exploratory change to how missing visual scores count

After examining the failures, we fixed one alternative before reranking. Each unencoded competitor kept its actual OCR rank and received the midpoint of the scored competitors for its unknown visual rank. Only the missing-rank assumption changed. The replay reproduced the original top ten for all 24 methods on every question under the prior rule before evaluating the alternative.

| Source | Ordinary | Full | Sparse primary | Sparse midpoint | Image-or-sparse midpoint | Sparse global range | Sparse format range |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 147 | 162 | 150 | 155 | 154 | 137–145 | 148–153 |
| pdf | 94 | 105 | 96 | 95 | 94 | 86–92 | 88–93 |
| scan | 53 | 57 | 54 | 60 | 60 | 51–54 | 59–60 |
| A | 71 | 81 | 72 | 73 | 72 | 64–67 | 68–72 |
| B | 76 | 81 | 78 | 82 | 82 | 71–79 | 78–82 |
| pdf/A | 44 | 53 | 45 | 44 | 43 | 38–41 | 39–43 |
| pdf/B | 50 | 52 | 51 | 51 | 51 | 46–51 | 47–51 |
| scan/A | 27 | 28 | 27 | 29 | 29 | 25–26 | 28–29 |
| scan/B | 26 | 29 | 27 | 31 | 31 | 25–28 | 31–31 |

The sparse midpoint rule recovered 155/288 compared with 150 for the primary sparse rule. It gained 8 questions and lost 2 against the named format-matched comparator (difference +2.1 percentage points, file-cluster interval -0.3 to +4.6). Most additional gains came from scans. Selecting all raster pages and random PDF pages at the same byte cost already recovered 59–60 of the 96 scan targets with the midpoint rule. Long-PDF coverage stayed close to ordinary OCR and below full vision. These are development results on the same cases that motivated the change. [Fixed diagnostic protocol](../../demo/library_transfer/visual_selective/fusion-sensitivity.md) · [All alternate-rank controls](visual-selective-index/fusion-summary.json)

## Reproduce the local comparison

Use the source snapshots, image and question vectors registered by the underlying visual index study. These commands reuse the frozen local data and check its original hashes. They need no model service.

```sh
.venv/bin/python -m demo.library_transfer.visual_selective.ranking
.venv/bin/python -m demo.library_transfer.visual_selective.outcomes
.venv/bin/python -m demo.library_transfer.visual_selective.diagnostics
.venv/bin/python -m demo.library_transfer.visual_selective.fusion
.venv/bin/python -m demo.library_transfer.visual_selective.outcomes
```
