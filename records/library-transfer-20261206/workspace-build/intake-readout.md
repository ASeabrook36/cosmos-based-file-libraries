# What the original workspace files contain

The local reader extracted 15,448 addressable items from 126 of 127 files before the benchmark questions were opened. A separate reader reopened each item at its source location and checked all 28,617 context links. This check establishes that the words and values exist where the reader says they do. Whether a nearby heading actually governs a value requires a separate check.

| Original workspace | Files with readable text | Source items | Items with context | Original bytes | Compressed result bytes | Local extraction time |
|---|---:|---:|---:|---:|---:|---:|
| Product manager | 47/47 | 9,538 | 8,059 | 941,014 | 187,776 | 1.50 s |
| Backend developer | 79/80 | 5,910 | 4,446 | 3,220,019 | 217,027 | 10.44 s |

The corpus has 42 Markdown files, 34 text files, 20 XLSX workbooks, 10 JSON files, five CSV files, five Java files, four Python files, two XLS workbooks, two legacy Word documents, one DOCX, one XML file, and one file with a PPT extension. That last original is a drawing-package stub with no slide part. The four legacy Office binaries yielded addressable content through local conversion. Source code was treated as inert text. Workbook chart labels and cached chart values are included. Embedded images are available in the originals and have no pixel transcription. The timings cover parsing and payload writing on this machine and exclude indexing, audit and answer time. Input and parser lock

## Mixed content in one file

**17 of 127 files** contained both structured material and at least two separate ordinary prose lines or paragraphs under the primary source-side rule. Seven of those 17 contained a grid or a multi-field JSON record. The other ten qualified through repeated explicit fields or section headings. Seven mixed files were Markdown, nine were TXT and one was DOCX. Only three of the 17 included two qualifying prose portions outside every retained context heading or field. A section can contain perfectly ordinary sentences.

| File classification | Product | Backend | Total |
|---|---:|---:|---:|
| Both structured material and separate prose | 7 | 10 | 17 |
| Structured material only under the body-prose rule | 40 | 52 | 92 |
| Separate prose only | 0 | 6 | 6 |
| Neither, including code and the presentation stub | 0 | 12 | 12 |
| Total | 47 | 80 | 127 |

A two-column, two-row grid was found in 36 files, a JSON object with at least three distinct keys in ten, three explicitly labeled text fields in 28, and two or more authored headings in 49. Files can meet multiple conditions. Of the 127 files, 14 included two substantial sentence-like values inside cells or labeled fields. Counting either embedded or separate prose raises the number of mixed files to 24. At the primary threshold, opening a whole file according to its extension would discard meaningful distinctions in the meeting minutes, for example. The December kickoff minutes have a prose body at original line 29 and a milestone table with separate phase and time columns starting at line 76.

The estimate depends on what counts as prose. The primary rule requires two ordinary body units, each with a sentence ending and at least 12 word-equivalents. Latin alphanumeric words count once and two Han characters count once. Reducing the threshold to eight raises the mixed count to 52, largely because the backend corpus includes short templated Markdown reports. Increasing it to 24 reduces the count to eight. Long prose held in a table cell is counted separately to prevent the same unit satisfying both parts of the primary rule. These are descriptions of two constructed workspaces. The experiment does not estimate the proportion of customer traffic served by either reading strategy. Per-file classification and sensitivity

## Do the worksheet headers govern the cells?

Of 8,246 nonempty worksheet values, 6,013 received an inferred column header. The reader found 262 distinct header cells from style or data-type transitions. A reviewer reopened eight source-randomized assignments across eight distinct sheets, four per persona. All eight were physically and semantically supported. For example, cell B204 in the NPS survey contains the age band 18–22 under B4, “Age Group.” Cell H12 in the activity-follow-up sheet gives dimensions and a maximum image size under H2, “Graphic Requirements.” On a Chinese department grid, blank rows separate the preceding region and C24 names the company governing the C25 entry. The eight checks sampled only activated assignments, so they say nothing about omitted headings. Review decisions · Selection and original coordinates

Two additional source inspections illustrate different failure modes. The legacy project schedule merges a May heading across several day columns. The reader can connect C7, day 26, to the original May heading at C6. D7, day 27, comes back with the row label but lacks May, even though the original merged cell covers that column. In the product sales dashboard, the authored BaseData B2 header says “Month,” while B3 contains “HuaBeiCompany” and subsequent rows also contain company names. A citation can reproduce the original inconsistency faithfully. The original label alone cannot certify that these are months. These two inspections were deliberately selected to explain limitations and are outside the eight randomized decisions.

Across both personas 636 formula cells had stored values. A further 344 had only formula text. Dates use the native date/time value in ISO form. The original number format and cached-value flag are recorded at the cell address. A user asking for an Excel-displayed percentage or a recalculated value may need additional handling.

The source-side evidence supports giving the reader region-specific alternatives inside the same file. It establishes neither how often an agent will choose the right alternative nor any answer-quality, latency or token advantage. The held-out question study measures those endpoints separately. Product source-coordinate replay · Backend source-coordinate replay
