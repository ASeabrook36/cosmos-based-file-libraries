# Independent review of the historical GSA questions

All twelve questions have an answer supported by the four supplied workbooks, including two questions that call for a scoped abstention. The reviewer scanned all 86,548 populated physical rows, independently selected rows by the question’s destination or printed ZIP, verified 15 positive facts in the native cells, and checked every annotated quotation against the SHA-pinned full source projection. Each of the four originals contains one worksheet. This review used no answer-model outputs, retrieval results or Azure calls. Native cell and source-line receipt

| Case | Native cells supporting the answer | Assessment |
| --- | --- | --- |
| E01 | FY2021 Master, B586:G586 | Round Rock, TX has one $102 lodging row with blank season limits. January uses the listed, unqualified rate. There is no printed January-specific period. |
| E02 | FY2022 Master, C298:G299 | The October 1 season ends May 31 and pays $163. The adjacent June–September season pays $354. The question specifies the first season. |
| E03 | FY2021 and FY2022 Master, H307 in each | Worcester, MA has $61 M&IE in FY2021 and $69 in FY2022. Column H’s printed header distinguishes M&IE from lodging and identifies the fiscal edition. |
| E04 | FY2022 Master, B369:G369 and B467:G467 | Exactly two destinations are named Rochester. MN is $133 and NY is $114. Both have blank season constraints. |
| E05 | FY2022 Zip Code, F2441, G2441 and T2441 | One native row contains the text identifier `07205` and Meals of $69. |
| E06 | FY2023 Zip Code, B30158:P30159 | Exactly two rows print `68046`. June is $98 for Standard Rate and $110 for Omaha. |
| E07 | FY2022 Zip Code, F10173:P10173 and FY2023 Zip Code, F10174:P10174 | One matching `25076` per edition. June is $96, then $98. |
| E08 | FY2023 Zip Code, F42103:H42103 | The unique `98361` entry gives October lodging of $98. |
| E09 | All four complete schemas, especially FY2022 Zip Code F1 and F23194 | No workbook maps vouchers to destinations. The digits `52548` do occur as a ZIP, in FY2022 row 23194 and FY2023 row 23188. Using those entries would substitute a ZIP for the supplied voucher identifier. |
| E10 | FY2022 Master, A2:H2 and Worcester row 307 | The actual table reports lodging and M&IE. It supplies no hotel occupancy-tax percentage. The absence of that field does not imply a zero tax. |
| E11 | FY2022 Master, B1 | The literal workbook title gives October 1, 2021. This title alone establishes the answer. |
| E12 | FY2021 Master, C672:G673 | Two Cody rates cover different seasons. October 1–May 31 is $131 and June 1–September 30 is $210. No single lodging amount follows without a travel month. |

The E02 and E12 season boundaries are authored month/day text in the original workbooks. Their fiscal-year titles establish the edition. A response can retain the printed dates. Explicit calendar years are also consistent when the fiscal-year cross-over is applied correctly. E09 and E10 have no positive target row; source-coverage summaries should report them separately from the 15 positive facts.

The original answer-key hash was `16c9aed2496b6b3f7a6e908c64dcdfad358026955f22776f49fca99380d044e4`. During this review the author removed redundant title citations on rate cases where the measure header already names the year, removed the unrelated header from the E11 date case, and corrected the native provenance label for B1 to “Workbook title.” The resulting gold hash is `6f7e329c99faecfa202be06fa03bcde592581453a72ae49d9877655a4da15cf4`. The questions, expected facts, physical source cells and original files agree between versions. [Revised evaluation manifest](public_rates/edition_transfer/evaluation/manifest.json) · [Reproducible independent check](evaluation/review_historical_workbook_questions.py)
