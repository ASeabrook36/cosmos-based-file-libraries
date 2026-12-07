# Whole physical OCR page when it fits, with the original passage ranking

Across 322 original questions on 28 multipage PDF files and 96 one-page scans, 290 have published answers and 288 have nonempty, completely valid evidence-page addresses. Of those, 109 have a substantive published answer that actually occurs on the marked OCR pages. 146 have a literal answer when short or generic values are also admitted.

| Evidence cap | Opened full first page / 322 | Substantive answer found on a correct page, flat / near / whole | Change vs stronger ordinary control, 95% file interval | All marked pages reached, flat / near / whole | Mean shown tokens, flat / near / whole |
|---:|---:|---|---|---|---|
| 900 | 244 | 47 / 43 / 43 of 109 | -3.7 pp [-7.5, -0.9] | 130 / 121 / 121 of 288 | 900 / 900 / 900 |
| 1900 | 321 | 57 / 55 / 54 of 109 | -2.8 pp [-7.0, +0.0] | 147 / 146 / 145 of 288 | 1900 / 1900 / 1900 |
| 5000 | 322 | 65 / 62 / 62 of 109 | -2.8 pp [-6.0, +0.0] | 169 / 167 / 167 of 288 | 5000 / 5000 / 5000 |

For the substantive content endpoint, the following comparison isolates the cases in which the first page actually fit. Page correctness uses publisher labels only after retrieval.

| Cap | First-page relationship | Eligible questions | Whole gains / losses vs nearby |
|---:|---|---:|---:|
| 900 | another first page | 49 | 0 / 0 |
| 900 | first page is marked | 36 | 0 / 0 |
| 900 | no complete-page offer | 24 | 0 / 0 |
| 1900 | another first page | 70 | 0 / 1 |
| 1900 | first page is marked | 39 | 0 / 0 |
| 1900 | no complete-page offer | 0 | 0 / 0 |
| 5000 | another first page | 70 | 0 / 0 |
| 5000 | first page is marked | 39 | 0 / 0 |

The first 35 passage addresses and full deduplicated page order reproduced exactly for all 322 queries. All arms traverse up to 128 entries of the same complete ranking. Each citation includes its file and original page number. Synthetic scan filenames were removed from the OCR body and retained in the citation. A failed whole-page fit returned exactly the neighbor packet. Reconstructing every returned interval and its label reproduced the charged token count.

The content score uses publisher answer text on a marked page. It matches Unicode-normalized, case-insensitive, whitespace-normalized literals with word boundaries. Numeric literals cannot match substrings of longer signed numbers, decimals or percentages. Scan alternatives are disjunctive. When the publisher requires a list, every list member must occur. A substantive alternative has at least one item with three letters or digits and excludes generic yes/no or missing-answer values. This score does not establish meaning, source attribution within a busy page, or adequacy for computation. The full-address score asks only whether any source text from every marked page was returned. It does not require the answer text.

The 95% interval resamples original files within source collection and panel, retaining all their questions together and choosing the stronger ordinary reader anew in every draw. The two datasets and questions were already used in retrieval experiments. No new human questions, answer-model calls, Azure or hosted embeddings were used. The original index had discarded its query vectors. The pinned local encoder recreated transient query representations and reused every source-passage vector.

[Per-collection and per-panel counts, controls and timing](results.json) · [Predeclared comparison](../../../../demo/library_transfer/affordable_pages/protocol.md)
