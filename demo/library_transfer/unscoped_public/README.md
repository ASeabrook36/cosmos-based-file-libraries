# Standalone questions in mixed file libraries

These two collections test how a reader searches an unfamiliar library when the user supplies a complete question in their own words. They keep each public dataset's original wording. An agency, character, technology, event, or other subject in that wording can help identify an answer source. The reader receives no extra file name, upstream answer, reviewer concordance or source suggestion.

## What the libraries contain

The public development inputs include published research articles and questions from QASPER, financial report tables and commentary from TAT-QA, fiction and multiple-choice questions from QuALITY, encyclopedic articles and questions from SQuAD, and agency guidance and dialogue turns from Doc2Dial. These are the documents or extracts supplied by the public datasets. Financial items generally contain the table and selected prose rather than the entire annual report. Research articles omit publisher figures and portions that the upstream dataset did not transcribe. The archived input URLs and checksums are present in each provenance file.

The first collection contains 72 documents and 182,020 words. The second contains 71 and 196,733 words. Both include 24 additional distractor documents from the same six families as the sampled question sources. A source whose questions were all excluded also remains visible during retrieval. File IDs, normalized titles and document bodies are disjoint across both panels and the prior three named-source sets. Each question stem is unique across the two new panels. A subsequent source identity check compared these panels with the separate locally authored, title-free development library. Ten whole source files in U1 and one in U2 had identical bytes there. Five of the 29 accepted U1 questions and two of 35 accepted U2 questions target one of those shared files. None duplicates a development question. The no-shared-file sensitivity retains 24 and 33 questions.

## Which questions can be answered in this setting

The first independent reviewer sees the question stem, the table of contents of the whole mixed library, short document leads and literal term occurrences. For fiction questions, the reviewer sees the stem alone. The four original answer choices return for source verification and for the eventual reader. The second independent reviewer checks the intended answer against the published text. For encyclopedia and research questions this check uses the upstream annotated paragraphs plus neighbors. Other families receive the complete archived source.

Original conversations often rely on an unstated earlier turn. Other questions require a spreadsheet, paper or company that the caller has already selected. Forcing a reader to guess a target can reward returning a fact about the wrong entity. These samples retain only cases in which the written request provides adequate scope and the source supports the keyed answer. The number remaining in each genre is a selection result. It does not establish the demand mix for a product.

The source auditor inspected every first-gate pass before any new reader was tested. This rejected some implicit file choices the first reviewer had allowed, including choosing an unnamed company because only one table happened to mention a particular accounting term. Each override and its reason is recorded. The raw two-review version remains in two-gate.json for sensitivity checks. Each excluded question can be traced to its source, reviewer decision and fixed explanation.

[Selection protocol](protocol.md) · [Review and scope correction details](review-protocol.md) · [Source-side correction list](scope-corrections.json) · [Panel records](../../../records/library-transfer-20261206/unscoped)

## Frozen selection

| Published domain | U1 accepted / sampled | U2 accepted / sampled |
|---|---:|---:|
| DMV guidance | 0 / 8 | 2 / 10 |
| Encyclopedia | 11 / 16 | 13 / 16 |
| Financial reports | 1 / 16 | 2 / 16 |
| Fiction | 12 / 16 | 13 / 16 |
| Research papers | 0 / 13 | 2 / 14 |
| Student aid | 5 / 9 | 3 / 10 |
| **All questions** | **29 / 78** | **35 / 82** |

The first blind reviewer identified the intended source for 50 and 49 questions respectively. The second accepted the official answer as supported for 41 and 40 of those. The source auditor excluded 12 and 5 additional, otherwise passing questions for an unstated referent. The 29 and 35 accepted questions come from 21 and 25 sources. A document-clustered comparison should account for 8 and 10 cases of paired questions from one source. The two panels contain 49 fiction or general-reference questions combined, three finance and two research. The latter two genres are too sparse for an independent conclusion.

Combined manifest and lock digests · U1 exclusions · U2 exclusions

## Reproduce the locks

From the repository root, use the environment and public input files recorded in the source manifests. The verification forms replay existing included-quota review receipts locally.

```sh
.venv/bin/python -m demo.library_transfer.unscoped_public.prepare --downloads /private/tmp/library-public-bench
.venv/bin/python -m demo.library_transfer.unscoped_public.review scope --verify
.venv/bin/python -m demo.library_transfer.unscoped_public.review support --verify
.venv/bin/python -m demo.library_transfer.unscoped_public.finalize
```
