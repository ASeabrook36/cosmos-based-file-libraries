# What changed in the historical GSA answers

The flat worksheet reader returned both Rochester entries in the FY2022 master. Its four answers gave **Minnesota, $133**, and **New York, $114**. Passage search and the earlier indexed reader each missed both entries and abstained on all four attempts. Native worksheet rows 369 and 467 identify the states and amounts. Both leave the season limits blank, so these lodging amounts apply in January. The earlier reader returned the printed header and title. The flat reader retained its entire packet and added just the two data rows, cited as `rates22.xlsx.md:L371-L371` and `rates22.xlsx.md:L469-L469`. This is the clearest example to show the study. [Source coordinates](historical-workbook-question-review.md) · Full reader receipts

Each question received one fixed search, two fresh answer attempts per model, and the same instructions. The readers could not ask follow-up questions in this experiment. The audit checked every answer against the earlier independent native-cell review, reproduced that review from all four original workbooks, and verified 660 delivered source ranges and 144 answer prompts against the frozen packets. All 144 attempts returned a substantive answer or an explicit abstention. Audit receipt

| Question | Passages | Earlier indexed reader | Flat worksheet reader | What happened |
| --- | ---: | ---: | ---: | --- |
| E01 · Round Rock, January | 0 | 0 | 3 | All four flat-reader answers gave $102 from FY2021. One citation spanned an undelivered blank line. The other methods found later editions. |
| E02 · Nantucket season | 4 | 4 | 3 | All twelve answers gave $163 through May 31. One flat-reader response cited the summer season and the next city. |
| E03 · Worcester across editions | 0 | 0 | 4 | The other methods established FY2021’s $61 M&IE. The added FY2022 row established $69. |
| E04 · Both Rochesters | 0 | 0 | 4 | Both same-named destinations and their January amounts were required. |
| E05 · Leading-zero ZIP | 0 | 0 | 4 | The FY2022 row for the text identifier `07205` established Meals of $69. |
| E06 · A ZIP with two destinations | 0 | 0 | 0 | All twelve readers correctly described insufficient supplied evidence. The published FY2023 sheet does have both records for `68046`, Standard Rate at $98 and Omaha at $110 for June. |
| E07 · June in two ZIP files | 0 | 0 | 4 | The two original rows for `25076` established $96 in FY2022 and $98 in FY2023. |
| E08 · Direct ZIP request | 0 | 4 | 4 | Both indexed methods returned FY2023 October lodging of $98 for `98361`. |
| E09 · Voucher number | 4 | 3 | 4 | All twelve declined to infer a locality. One indexed answer cited ranges crossing blank lines. |
| E10 · Occupancy tax | 4 | 4 | 2 | All twelve correctly said the tax percentage was unavailable. Two flat-reader answers cited the header while adding a statement about the Worcester row. |
| E11 · Effective date | 4 | 4 | 4 | The effective date was October 1, 2021. |
| E12 · Cody, unknown month | 4 | 4 | 4 | All twelve explained why a month was needed and gave both rates and periods. |

Each column reports fully supported answers out of four per question. Four questions moved from 0/4 under both earlier methods to 4/4 under the flat reader. Across the five genuinely changed openings, the earlier indexed reader scored 0/20 and the flat reader 19/20. Across the seven byte-identical openings the corresponding scores were 23/28 and 21/28. These latter differences arose after retrieval. There were three pairs with both an identical prompt and an identical answer, and all three pairs received identical outcomes. Across fifteen positive facts, the opening evidence contained every required source line for 3, 6 and 13 facts respectively. Frozen packets and per-case counts

## Accuracy and citation sensitivity

| Model and measure | Passages | Earlier indexed | Flat worksheet |
| --- | ---: | ---: | ---: |
| Sol · fully supported answers | 10/24 | 12/24 | 22/24 |
| Sol · complete requested facts against original cells | 10/24 | 12/24 | 22/24 |
| Luna · fully supported answers | 10/24 | 11/24 | 18/24 |
| Luna · complete requested facts against original cells | 10/24 | 12/24 | 22/24 |

The two models agreed on which requested facts they could supply. No method lost a requested fact that either earlier method had answered. On E06 all models abstained on every attempt despite the answer being present in the library. The flat matcher left the opening unchanged for the question’s “ZIP sheet … associates with 68046” wording. The missed source rows account for the failure in this fixed-packet test. [Question wording](public_rates/edition_transfer/evaluation/questions.json) · [Native rows](public_rates/edition_transfer/provenance/native-targets.json)

The frozen grader flagged six answers for a material extra, all from Luna. Three flags were triggered by citations bridging a blank source line on E01, E07 and E09. One E06 answer summarized the dates of the material it had seen without a citation. Both E10 answers correctly abstained about tax and cited the schema. One also named Worcester’s two measures, and one gave their figures, $125 and $69. The actual Worcester row, native row 307, was delivered in another passage that neither answer cited. The first E10 penalty is debatable given the absence question. The second leaves both numbers without their row citation. None of those six flags identified a wrong amount in an affirmative answer. One Sol passage-only E01 abstention referred to a missing “January lodging column.” The FY2021 master actually uses a lodging column and seasonal dates. The wording had no effect on the failed answer.

Allowing a citation to bridge only a verified **blank** line would raise Luna’s indexed score to 12/24 and flat score to 19/24. The official contiguous-line sensitivity keeps the original scores because the blank lines were never delivered. The E02 citation points to the wrong printed rows under either rule. Preserved strict grading · Published contiguous-line check

A stricter audit asked whether a passing positive answer itself explicitly cites **every** annotated original line, including headers. Among passing flat-reader answers on the ten positive questions, Sol did so on 14/18 and Luna on 5/16. Luna’s two E07 answers used unambiguous shortened row references after naming each workbook. Accepting these inherited filenames gives 7/16. Other answers often cite the correct original row while the reader has to find its column labels in the delivered packet. This diagnostic distinguishes readable source support from a mechanically self-contained citation. All three methods and denominators

## What the demo reads

An instrumented request for E04 denied access to the sibling evaluation directory and known answer-key files during the call. One-off search on the four original workbooks, one-off search on the imported library, and real MCP stdio search on the imported library returned the **same complete structured result**. The access trace shows the four original files in original-folder mode. In published-library mode it shows just the snapshots, manifests and coordinate maps. None of the three attempted to open the questions or gold. This verifies actual demo data flow for this study. The host account’s ordinary filesystem permissions still apply. Read trace · [Try the local demo](quickstart.md)
