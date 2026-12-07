# When do agents open a nearby passage, a section or a chapter?

Both models got the same opening hits from 23 previously unseen documents. The published questions came with an active file. Within that file, the models chose among up to nine priced source reads. The two interfaces gave corresponding options exactly the same cost. One used real headings and their source boundaries and the other offered contiguous ordinary windows. Each model could make two reads within a cumulative 5,500-token source allowance, or answer immediately.

The files contained 540,311 words across six families. On 15/23 questions at least one affordable authored option differed materially from its ordinary window. Other questions stayed in the comparison, including misses by the heading parser.

## Every question

| Model and interface | Correct / supported | Zero / one / two reads | Mean source tokens | Mean menu tokens | Median total seconds | Mean provider input / output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna · windows | 8 / 1 | 0 / 15 / 8 | 2391.5 | 227.9 | 28.16 | 48548.5 / 226.1 |
| Luna · headings | 9 / 3 | 1 / 18 / 4 | 2856.5 | 202.0 | 30.06 | 43568.7 / 231.8 |
| Sol · windows | 10 / 8 | 1 / 16 / 6 | 3525.7 | 227.9 | 30.64 | 54855.3 / 397.3 |
| Sol · headings | 10 / 9 | 0 / 19 / 4 | 3761.7 | 202.0 | 35.91 | 59712.6 / 601.7 |

For fully supported answers, the heading interface had 5 paired wins, 2 losses and 39 ties. Its change was +6.52 percentage points with a 95% paired interval of -2.17 to +15.22 points.

## A distinct inferred range was available

| Model and interface | Correct / supported | Zero / one / two reads | Mean source tokens | Mean menu tokens | Median total seconds | Mean provider input / output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna · windows | 6 / 1 | 0 / 11 / 4 | 2074.9 | 227.2 | 28.16 | 46778.3 / 231.5 |
| Luna · headings | 6 / 2 | 1 / 11 / 3 | 2621.1 | 187.6 | 30.06 | 42545.5 / 235.1 |
| Sol · windows | 8 / 7 | 1 / 9 / 5 | 3516.4 | 227.2 | 34.6 | 56740.7 / 410.7 |
| Sol · headings | 8 / 7 | 0 / 12 / 3 | 3878.3 | 187.6 | 35.14 | 62948.5 / 697.6 |

For fully supported answers, the heading interface had 3 paired wins, 2 losses and 25 ties. Its change was +3.33 percentage points with a 95% paired interval of -10.00 to +16.67 points.

## An independently confirmed distinct range was available

| Model and interface | Correct / supported | Zero / one / two reads | Mean source tokens | Mean menu tokens | Median total seconds | Mean provider input / output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna · windows | 4 / 1 | 0 / 7 / 3 | 1728.3 | 227.3 | 27.65 | 44616.4 / 228.8 |
| Luna · headings | 3 / 1 | 1 / 6 / 3 | 3051.2 | 183.7 | 30.43 | 43781.6 / 216.8 |
| Sol · windows | 6 / 5 | 1 / 6 / 3 | 3513.9 | 227.3 | 36.12 | 56831.7 / 455.4 |
| Sol · headings | 5 / 4 | 0 / 7 / 3 | 3804.1 | 183.7 | 27.81 | 61174.8 / 637.2 |

For fully supported answers, the heading interface had 1 paired wins, 2 losses and 17 ties. Its change was -5.00 percentage points with a 95% paired interval of -15.00 to +5.00 points.

## Which source did the agent open?

| Model and interface | Nearby | Intermediate / section | Long / chapter | Whole inferred sections / chapters opened | Opens paired with a verified whole unit | Fully supported answers citing newly opened lines |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna · windows | 14 | 13 | 4 | 0 / 0 | 3 | 1 |
| Luna · headings | 7 | 13 | 6 | 12 / 0 | 6 | 0 |
| Sol · windows | 6 | 10 | 12 | 0 / 0 | 5 | 5 |
| Sol · headings | 5 | 8 | 14 | 5 / 4 | 5 | 7 |

Intermediate and long choices fall back to the ordinary window when an authored level is absent or too large. The detailed results distinguish actual whole-section and whole-chapter reads. A newly cited line means an original line range absent from the opening and supplied by a real tool call.

A separate blind source-layout review confirmed the beginning, ending and claimed level of 18/46 distinct inferred source units. These judgments stayed hidden from the search and answering models.

Across the selected files, the ordinary hybrid indexes used 9.19 MB. Initial retrieval with both menus took 171.3 ms at the median on the local machine. These times are included in total latency. Model calls also include CLI startup, tool handling and provider scheduling. No Azure service was involved.

[Recorded reads and provider usage](hierarchy-navigation-qualified/navigation-results.json) · Frozen input and option costs · Independent layout audit · Original document inventory
