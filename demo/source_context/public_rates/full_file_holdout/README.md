# Eight fresh travel questions on the complete national files

The search library contains 54 files, including both entire GSA ZIP workbooks with 42,358 data rows each. The six positive questions cover one leading-zero ZIP, a named master rate on a date, conflicting unqualified rows, an explicitly named county, a ZIP-to-master season join through DestinationID, and one rate revised between editions. Two other questions test whether the reader recognizes an expense voucher number and an unprinted tax measure. The authorized corpus is the same complete mixed library used for both interfaces. [Frozen questions](evaluation/questions.json) · [Source facts and quoted full-library lines](evaluation/gold.json) · [Full-library document hashes](evaluation/manifest.json)

The deterministic source sampling excluded all 159 ZIPs from the earlier travel samples, all 64 previously sampled nonstandard destination names, and destinations named in the three earlier question sets. The generic Standard Rate remains a legitimate competing row. Six newly selected ZIPs appear across these eight questions. A location can already be present in a complete source workbook even though its newly asked question, ZIP, and keyed facts are fresh. All selections and answers were fixed without looking at the new retrieval interface, its results or any model answers for this cohort. [Sampling plan](provenance/sampling.md) · [Official GSA downloads](https://www.gsa.gov/travel/per-diem-rates/per-diem-rate-files)

Reproduce the checks offline with the five pinned agency originals and the complete mixed library. The [earlier download and verification recipe](../../libraries/native-travel/README.md) obtains the four spreadsheets and one Word source. The mixed-library builder adds the included Census and prose documents. Its output path must be new.

~~~sh
.venv/bin/python demo/source_context/build_mixed_library.py \
  --gsa-originals /path/to/gsa-originals --output /tmp/fli-complete-mixed

.venv/bin/python demo/source_context/public_rates/full_file_holdout/provenance/verify_holdout.py \
  --originals /path/to/gsa-originals --library /tmp/fli-complete-mixed

.venv/bin/python demo/source_context/public_rates/full_file_holdout/provenance/cross_audit.py \
  --originals /path/to/gsa-originals --corpus /tmp/fli-complete-mixed/corpus
~~~

The first verifier decodes original Office XML, groups every ZIP row, checks the effective master season and joins original values to headers and snapshot lines. The second reads the original cells with openpyxl, independently groups the selected ZIPs, reconstructs the season join and verifies every quoted line. The reader evaluation uses the complete corpus and the separate fresh files in this evaluation directory. [Original cell addresses and candidate families](provenance/native-checks.json) · [Independent cell audit](provenance/cross-audit.json)
