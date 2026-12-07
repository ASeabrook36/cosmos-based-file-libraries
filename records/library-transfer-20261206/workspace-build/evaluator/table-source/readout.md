# What the workplace table questions actually measure

Both frozen workspaces contain 208 held-out questions. Sixty-two ask for at least one table operation, including 34 table-only questions and 28 that also need another kind of evidence. On those 62 questions, all 67 published table programs could be independently interpreted on the publisher’s derived tables. All operands and row ranges could be located in the 23 original worksheets. **58 of 62 questions kept the same operations and results when executed on original typed cells.** One artifact per worksheet records the file digest, sheet, header cells, source row mapping, columns and inspected transformations. Coordinate-level verification

| Original question population | Table questions | All table sources located | All operations faithful to original typed cells |
|---|---:|---:|---:|
| Product manager | 17 of 35 | 17 | 14 |
| Backend developer | 45 of 173 | 45 | 44 |
| Table-only questions | 34 | 34 | 30 |
| Questions combining evidence types | 28 | 28 | 28 |
| Both workspaces | 62 of 208 | 62 | 58 |

This checks the table portion of a multi-source question. It measures computational fidelity and does not grade an agent's answer. Repeated programs matter. Of 67 program occurrences, 63 were faithful. Counting the 46 distinct table/program pairs once gives 42 faithful. The source check used the original Excel files and read-only native cell readers, including a binary XLS reader. The evaluator interpreted a restricted set of operators directly and never ran uploaded code or workbook formulas. [Method and complete per-question checks](results.json)

Across 8,626 compared original body cells, 4,546 matched with the same type, 893 numbers became text, 3,044 no-value cells became empty strings, and 143 cells containing the literal word “None” became empty strings. The first-row import created 303 placeholder field names for blank headers. Twenty-one source formula cells have no cached value. Row counts can be mechanically correct yet unfamiliar to a reader. Of the 33 questions using an unfiltered body count, 13 count at least one physically blank worksheet row within that range. Original cells and transformation counts

## When the publisher chose the wrong field

The seven product-manager table-only questions phrased as business analyses all had a material issue with the published calculation, its stated scope or its chosen fields. A rounded benchmark number can still coincide with a defensible calculation. The other questions mostly ask about file inventories, row counts or specific named columns. These seven do not estimate customer error rates. [All seven independent original-cell readings](results.json)

| Actual question | Published result | What the original worksheet supports |
|---|---:|---|
| How many users launched the app? | 1 | The launch row shows **3,200,000 monthly active users** and a **100.0% conversion rate**. The program sums the rate. |
| How many negative responses were recorded? | 0 | The annotated sheet records **nine negative and one positive**. The program searches the numeric sentiment-score column for “Negative.” |
| Average performance rating for all teams | 1.82 | Nine individuals have four Excellent and five Good ratings. The program applies a numeric scale and includes non-record rows. Using that scale on the nine actual ratings gives 1.56. |
| Average DAU/MAU for the months tracked | 0.34 | The program selects January alone (0.335). January and February actuals average 0.3435, which also rounds to 0.34. Including the separately marked March estimate gives 0.3517. |
| Feature with most functional requirements | Feature 11 | The original numbers have a three-way tie at 24 for Features 4, 14 and 1. Sorting the publisher's text values produces the benchmark result. |
| Feature with longest estimated duration | Feature 15 | Feature 7 has the original maximum of 33 days. The benchmark sorts the text versions of the numbers. |
| Average distribution cost across products | 0.08 | The three product columns give 0.05, 0.08 and 0.06. Their average is 0.0633. The program uses the middle column. |

The original launch workbook is `product_manager/task_386/DAU_behavior_logs_2025Q4-2026Q1.xlsx`, revision `a70a92be20386d809ed5ffa8476d34e9c5fe76fe64b39191402f8921eb49d3aa`. On sheet `路径漏斗分析`, B4:B5 identifies the launch, C4:C5 gives MAU and 3,200,000, and D4:D5 gives conversion rate with the number format `0.0%`. The original survey workbook is `product_manager/task_386/NPS_survey_data_2026-02.xlsx`, revision `38e225cd0011119f635bab64f502e3c0cc1c3a4b619b851e872167be1504e5ae`. On `Kai Fang Ti_NLPBiao Zhu`, E4 labels polarity, E5:E13 say Negative, E14 says Positive, and F4 labels the numeric score. [Original question wording, values, formats and positions](results.json)

The backend exception is a nonblank count. The original campaign-description column contains 107 nonblank cells. The derived table erases 23 cells containing the literal string “None,” leaving 84. The correct count depends on whether the requested operation means a nonempty original cell or a substantively supplied description. Source comparison and program

An independent source-only reviewer confirmed the active-user count of 3,200,000 and found a broader survey total in A2. It explicitly reports 847 labeled negative responses across the survey. Nine of the ten individual examples printed on the worksheet are negative. The question’s intended scope determines which of those two counts is appropriate. Both original readings differ from the published reference of zero. Independent workbook readings and coordinates
