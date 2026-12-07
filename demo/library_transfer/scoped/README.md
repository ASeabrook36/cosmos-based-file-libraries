# Reading a file named by the user

When a user explicitly names one file, the service can resolve that title to its document ID and search the actual question inside that file. The flat reader, nearby reader and structure-aware readers all received this capability. A duplicate title, missing title or stale title leaves the original question available for library-wide search. The local test handled punctuation inside titles and preserved source-file hashes and offsets. All 48 published-A questions named an unambiguous title.

## Evidence

| Reader | Complete official witnesses before scoping, out of 32 | After scoping | Wins / losses | Mean returned tokens before → after, all 48 |
|---|---:|---:|---:|---:|
| Passages | 22 | 23 | 2 / 1 | 887 → 801 |
| Passages with neighbors | 23 | 27 | 4 / 0 | 888 → 801 |
| Structure | 21 | 21 | 1 / 1 | 890 → 822 |
| Structure with catalogue aliases | 24 | 24 | 1 / 1 | 886 → 819 |
| Catalogue bundles, 760-token ceiling | 20 | 21 | 2 / 1 | 745 → 692 |
| Catalogue bundles, 900-token ceiling | 20 | 21 | 2 / 1 | 886 → 804 |

Of the 48 questions, 16 financial and literary questions lack official source coordinates. Of the remaining 32, 8 public-service questions had problematic answer keys. Excluding those 8 changes nearby from 15/24 to 19/24 and structure from 13/24 to 13/24. Every nearby-reader gain remains. These metrics measure complete official text coverage; a partial long paragraph may already answer the question.

A supplementary check anchored all eight financial questions to the original table headers, dates, units, operands or narrative sentence. Every scoped arm exposed all eight. Before scoping, ordinary passages, nearby text and structure exposed seven each, and aliases and bundles exposed all eight. For one installation-revenue question the table’s “in millions” label came after the table and several prose paragraphs. The local witnesses were fixed from the source readings and upstream arithmetic before checking those finance packets. [Financial witnesses](finance-a-witnesses.json) · Supplementary results

The nearby reader improved by two questions in the research papers and two in the encyclopedias. Its unscoped packets in both groups already contained a single document per question. Removing the title terms prevents them from crowding out the substantive question. Fixing the document also changes relative within-file ranks. The ablations separate these effects.

| Nearby reader search | Complete witnesses out of 32 |
|---|---:|
| Original title and question, global ranking | 23 |
| Original title and question, rank inside file | 25 |
| Title stripped, global ranking | 26 |
| Title stripped, rank inside file | 27 |

Short files account for much of the evidence-token reduction. With scoping, the nearby reader averaged 602 tokens for financial excerpts, versus 886 previously. For student-aid questions it averaged 732 versus 891, and for DMV questions 803 versus 890. Long fiction and encyclopedia texts continued to use close to the 900-token budget. The shared machine's median warm nearby search was approximately 3 ms in both runs. Building the unscoped index, catalogue and all 24 file-local views took 23.2 seconds in the scoped experiment. A production implementation can compare one physically filtered index with cached file-local statistics. Those deployment timings were not measured here.

The 24 documents and 48 publicly authored questions are a named-file reading test. General library search without a title takes the original path. File selection failures on unnamed queries and ambiguous real user mentions require separate testing.

## How far the evidence budget can fall

The supplementary lower-budget comparison included all three ordinary readers, both scope conditions and 450, 600, 750 and 900-token caps. All 288 repeated 900-token packet strings matched the primary run exactly. At 750 tokens the named nearby reader still exposed 27/32 publisher-coordinate questions and used 678 tokens on average versus 801 at the 900 cap. But it dropped from 8/8 to 6/8 on the independently anchored financial questions. At 450 tokens it exposed 24/32 and 5/8 with 426 tokens on average. An evidence budget that looks lossless on the publisher-coordinate subset loses some document types’ evidence. All 24 budget/reader/scope combinations

## Answers from both models

Fully supported answers across all 48 named-file questions changed as follows. Each ordinary reader and both models received the same known file restriction.

| Model | Passages, previous → scoped | Nearby, previous → scoped | Structure, previous → scoped |
|---|---:|---:|---:|
| Luna | 26 → 27 | 24 → 26 | 27 → 26 |
| Sol | 39 → 40 | 37 → 40 | 42 → 37 |

On Sol, structure had previously led nearby by five questions. With file scoping nearby led by three. This change in their relative performance was −16.7 percentage points, with a document-clustered descriptive 95% interval of −31.25 to −2.08. For the two models pooled, the change was −11.46 points (−26.04 to +0.03). Removing the eight independently flagged original public-service questions leaves a similar −11.25 points (−28.75 to +2.56). This result demonstrates that giving baseline readers the explicit file permission can change a product comparison. The improvement of nearby in isolation is uncertain in this small sample.

The mean total native input and output fell by 59–81 tokens depending on model and reader. Scoped median answer times were 46.1–48.9 seconds, compared with 8.5–11.7 seconds in the separately timed previous run. The concurrent runs do not isolate the model latency attributable to retrieval. Each answer used one prompt with zero follow-ups. Ten byte-identical previous prompts and their answers were reused. Two independent rubric reviews and disagreement adjudication covered every distinct scored answer card. One incomplete judge batch omitted a case and was archived before rerunning its entire unchanged prompt. All 288 answer records and all final grades replayed successfully.

[Paired effects, source sensitivity and cost](../../../records/library-transfer-20261206/scoped-a-model-comparison.json) · Scoped native outcomes

## Reproduction

The scope resolver and file-local reader are available in [reader.py](reader.py). The frozen experiment uses a neutral question file and ingest-verified titles. Directions and native decision criteria are in [the protocol](protocol.md). The response to a query includes the resolved document, reason for that decision, actual search query and source receipts. All packet exposure metrics · Native stage manifest
