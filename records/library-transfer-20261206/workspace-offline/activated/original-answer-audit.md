# Did the assistant actually give the workbook answer?

For the seven historical questions on which a source operation fired, the two local models produced 42 answers. The source operation produced **3 fully supported answers across 14 attempts**. Passage search and passage search with neighboring text each produced **0 across 14**. Three source scenarios supplied these seven questions. The feature fired on 7 of the 208 questions in the two historical libraries.

| Check across both models | Flat | Nearby | Source operation |
|---|---:|---:|---:|
| Gave the complete underlying value, including the ordinary product-field interpretation | 0 | 0 | 5 |
| Gave the complete answer with accurate attribution and the original named field | 0 | 0 | 3 |
| Gave the published reference value | 0 | 0 | 2 |
| Cited an independently reproduced calculation | 0 | 0 | 12 |

Two responses explain the gap between five correct values and three fully supported answers. One attached a count of 50 to an invented GitHub location. Another gave 14, the actual number of nonempty entries in the “Product” column. The question quoted “Product List”, which is the worksheet and title, so the literal field request has ambiguous scope. Both models found one of the three features tied for the numeric maximum. Neither supplied all three. A flat answer also named one tied feature.

For the survey worksheet, the correct original row count is ten. Both 7B passage controls returned 847, the survey-wide count of labeled negative responses. The 1.5B model with the operation returned ten and cited the verified calculation. The 7B model saw the same certified value but answered only “sufficient”. The initial automated grader mistakenly credited this as a complete answer. Replaying the native calculation and checking the literal answer give different information.

Every original worksheet was reopened against its file SHA. The audit independently enumerated populated native rows or computed all tied maxima from numeric cells, compared these with the verified operation, and checked each model’s actual answer text and citations. A separate field preserves the unchanged original local-judge score for every answer. Original files, cell positions, response SHA and judgments · [Measured query and answer costs](all-latency.json)
