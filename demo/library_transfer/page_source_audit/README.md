# What the scanned-page benchmark can establish

The 96 original pages come from two fixed 48-page DocVQA validation draws. An independent source reviewer classified each page from its complete OCR and approximate line positions, without the question, reference or retrieval results. A separate source review checked whether each question's answer and its relationship to the requested field were present. These are page-level classifications. The study does not open the rest of a multi-page original.

| Dominant page layout | A | B |
|---|---:|---:|
| Table or itemized list | 19 | 15 |
| Form | 14 | 9 |
| Correspondence | 3 | 3 |
| Narrative paragraphs | 2 | 8 |
| Substantial mixed layouts | 6 | 4 |
| Other | 4 | 9 |

The 13 other pages include charts, a diagram, title pages, an addressed postcard and a cover. These particular archival scans emphasize lists, forms and figures. Ten selected pages have predominantly narrative paragraphs.

## Original image checks

Before inspecting a page, the auditor selected five neutral IDs per panel by hash. All ten original public PNGs visibly support their official answers. Nine preserve the necessary information directly in the OCR, and one needs a small correction to a signature role. A personnel budget places a secretary and 2,200.00 on the same baseline, next to a neighboring job with a different amount. A résumé puts an M.S. above its year. A densely printed narrative has a centered page number. These word positions and heading relationships exist on the original pages.

The full-page source check flagged 15 non-explicit cases. A separate normalized substring check flagged eight. The auditor inspected all of these in addition to the prospective sample, checking 26 unique original images overall, 13 per panel. It retained raw model classifications as well as visual observations. For example, interleaved columns split the phrase “on back of this receipt.” A complete official-answer substring is absent, although both pieces and their relationship survive. Conversely, “Grants” appears among three legend labels even though the dotted pattern identifying it is lost from the OCR.

| Final source-evidence assessment | A / 48 | B / 48 |
|---|---:|---:|
| Explicit in OCR and its positions | 42 | 39 |
| Recoverable through OCR repair or inference | 4 | 3 |
| Materially conflicting OCR evidence | 1 | 1 |
| Critical quantity, text or figure relation irrecoverable from OCR | 1 | 5 |

The two conflicting cases preserve hints toward the correct answer alongside contradictory or incomplete evidence. A ticket loses its handwritten beneficiary but retains a matching cardholder name. An administrative voucher misreads the claimed amount and gives conflicting readings of the deduction. The six irrecoverable cases involve one year, one telephone digit, an omitted country heading, a figure connector, a legend swatch and the competing quantities needed to prove a table maximum. The underlying image distinguishes them. These are diagnostics for an image-reading fallback. All 96 remain in the primary benchmark.

For the 70 pages without an image recheck, the reported status is the separate whole-page OCR review. The 16 targeted image checks were intentionally enriched for problems and cannot estimate an OCR failure rate on their own. The ten prospective images offer an independent spot check. One source reviewer’s layout classification per page and this particular English-language archive limit the genre claims.

Full audited rows and exact image hashes · Ten prospective image observations · [Source audit protocol](protocol.md) · [Pinned public source dataset](https://huggingface.co/datasets/pixparse/docvqa-single-page-questions/tree/13619c00b32b50729b6e50b4bb0aa4b355698f3f)
