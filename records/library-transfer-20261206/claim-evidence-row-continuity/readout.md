# Did the returned table cells still identify the same row?

On **48 of 192 natural claims**, every acceptable published evidence set required at least two cells from the same original table row. At the 900-token allowance, ordinary 190-token passages returned all required facts on 35 of those questions. The structural reader returned them on 34. **The ordinary reader also preserved the original span connecting the marked cells on 32 questions. The structural reader preserved it on three.** This held in both independent libraries, 12 versus one out of 18 and 20 versus two out of 30. [All verified physical source scores](results.json)

| Reader at 900 tokens | All marked content, /48 | Content and publisher context | Same-row fields under one citation block | Original span joining the fields | Full original row |
|---|---:|---:|---:|---:|---:|
| Ordinary 190-token passage | 35 | 32 | 32 | 32 | 31 |
| Same with neighbors | 32 | 28 | 29 | 29 | 28 |
| Ordinary 425-token passage | 32 | 28 | 32 | 32 | 32 |
| Same with neighbors | 36 | 33 | 35 | 35 | 35 |
| Structural values and their governing context | 34 | 33 | 11 | 3 | 3 |
| Same structural candidates with physically nearby text | 34 | 31 | 10 | 10 | 6 |
| Structural values searched and shown without governing context | 34 | 31 | 6 | 6 | 6 |

With the 160-token allowance, ordinary 190-token passages and structural openings both returned every marked fact on 12/48. The original row span survived on 12 and two respectively. Another three claims had both row-dependent and other acceptable alternatives. Their scores are available separately. The denominator of 48 excludes questions where one marked cell might still need unmarked row details to interpret it. Some readers can express a relationship across separated ranges using a stable identifier for the common row. The source handles in this particular trial identified numbered blocks and articles only. [Criterion, eligibility and alternatives](../../../demo/library_transfer/claim_evidence/row_continuity.md) · All 3,360 reviewed packet geometries

**What happened in the blind answer review.** Three of the nine claims selected for the earlier review met the same-row criterion. Ordinary passages kept the row intact on all three and produced six correct verdicts across the two models, five fully supported. The structural reader separated the original marked cells on two claims and lost marked content on the third. It produced two correct verdicts and one fully supported answer across those six attempts. On the remaining six claims each method produced four fully supported answers in 12 attempts. These nine had already been chosen because the publisher context scores changed. Their answers illustrate a specific failure and do not estimate the population benefit of preserving rows. [Paired verdicts and quotations](../claim-evidence-blind-diagnosis/paired.json)

The football claim shows how the effect can arise. The section label “Conference changes and new programs” was present. The structural opening showed one block joining Central Oklahoma to its new conference and a separate block joining “Former conference” with “Independent.” The ordinary opening displayed the team and both conferences in one original row. Both models could justify the move using that row. Keeping the source relationship visible is part of retrieving a table fact, even when a benchmark separately credits seeing every cell. Original anonymous source openings
