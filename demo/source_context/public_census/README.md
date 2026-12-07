# Census population workbook transfer cohort

Sixteen questions ask a reader to recover figures from the Census Bureau’s Vintage 2024 and Vintage 2025 state POP and CHG workbooks. The four sheets overlap in the dates, geographic areas and values they report. Each question about a number identifies the intended workbook. Three questions require the reader to recognize that a geography, age breakdown or year is missing. The geography sequence was drawn from the 50 states and the District of Columbia using Python’s Random with seed 2026120315. The last question tests the publisher’s Puerto Rico ranking exception. [Vintage 2024 release](https://www.census.gov/newsroom/press-kits/2024/national-state-population-estimates.html) and [Vintage 2025 release](https://www.census.gov/newsroom/press-kits/2026/national-state-population-estimates.html)

The author sealed the questions, expected answers and reference coordinates before any retrieval or model run on this cohort. The workbook contains four different “Percent” columns for overlapping change periods and national rankings. The questions exercise parent headers, the April 2020 base and July 2020 estimate, historical revisions, absolute versus percentage growth, negative change, and the difference between an estimate date and its publication date. This purposive sample measures these errors. Its question mix does not estimate their frequency in a file library.

## Reproduce the answer key

The verification script reads the six original publisher inputs. It parses the native worksheet XML, shared strings and merged-cell ranges independently of the search representation. It reads only the text corpus to verify the final cited lines. The separate Census ALLDATA CSVs provide independent values for 22 numeric facts. Checks compare population levels and counts exactly, recalculate change percentages from their denominators, and recompute national ranks across the 50 states and the District of Columbia. The workbook legend and the Census release page confirm the other two positive facts. [2024 ALLDATA](https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/state/totals/NST-EST2024-ALLDATA.csv) and [2025 ALLDATA](https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv)

From the repository root, put the four original XLSX files in `originals` using the names in the corpus, minus the final `.md`. Put the two ALLDATA CSVs in `validation` with their publisher basenames. Copy the sealed corpus into an empty replay directory and run the verifier. The replay needs Python 3 and the standard library.

```sh
mkdir -p /tmp/census-native-replay
cp -R demo/source_context/libraries/census/corpus /tmp/census-native-replay/
python3 demo/source_context/public_census/verify_cohort.py \
  --originals originals --csv-dir validation --study /tmp/census-native-replay
shasum -a 256 /tmp/census-native-replay/evaluation/manifest.json
```

The expected manifest SHA-256 is `282884a099778426c4ed4aae2d2e45c42d2403de597be77f64a07dbf345adf52`. The [case specification](case-spec.json) lists intended variables and geographies. The [sealed study](../libraries/census/) contains the four text files, standard question/gold/manifest JSON and an independent check for each positive claim under `provenance/independent-gold-check.json`. Its receipts bind workbook bytes, original sheet and cell, raw stored value, merged header anchors, CSV record and computed comparison. A value cell may have a different literal decimal spelling in XML and in the parsed spreadsheet text. The verifier records both and requires identical binary floating-point values. All quoted evidence exactly matches the projected source line. Blank worksheet rows count toward line numbers.
