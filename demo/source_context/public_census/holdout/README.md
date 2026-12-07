# Twelve fresh questions on the original Census workbooks

The holdout keeps all four complete Vintage 2024 and Vintage 2025 state POP and CHG workbooks in the original source library. It changes the questions, and every state named is new to the holdout. The cases include competing annual and cumulative percentage-change ranks, a historical estimate and its revision, a change count and its rank, a region ranked among four regions, a displayed dash for a percentage rounded to zero, a national total with an inapplicable rank, and two genuine omissions. The underlying agency verification CSVs contain division and population-component fields that readers cannot find in the four workbook tables. [Original Census study and publisher links](../README.md) · [Prespecified selection method](provenance/sampling.md)

The 12 questions contain 22 required facts. Ten questions have at least one workbook result. Two ask about missing dimensions. One of the ten asks the reader to distinguish two possible rank columns when a start date is missing. The signed historical revision can be calculated from the two printed estimates. No retrieval runs or trial model answers informed the questions or expected values. [Questions](evaluation/questions.json) · [Gold and exact source ranges](evaluation/gold.json) · [Frozen hashes](evaluation/manifest.json)

From the repository root, regenerate and compare the frozen evidence offline using the included four original XLSX files and the two independent ALLDATA CSVs.

~~~sh
.venv/bin/python demo/source_context/public_census/holdout/provenance/verify_holdout.py
.venv/bin/python demo/source_context/public_census/holdout/provenance/cross_audit.py
~~~

The first verifier independently decodes the original worksheet XML and calculates values and rankings from the separate agency CSVs. The second uses openpyxl and exact fractional arithmetic. They verified 18 printed numeric cells, including ten rankings, and the signed revision, native legend, two missing dimensions and 96 quoted source ranges. The location of each header, value and original source file remains in the public audit. [Agency cell checks](provenance/agency-checks.json) · [Independent audit](provenance/cross-audit.json)

A runner that requires corpus, provenance and evaluation directories together can use an empty local working directory. This command copies the original four corpus views and all original grid coordinates, then installs the fresh evaluation.

~~~sh
study_dir=$(mktemp -d)
cp -R demo/source_context/libraries/census/corpus demo/source_context/libraries/census/provenance "$study_dir/"
cp -R demo/source_context/public_census/holdout/evaluation "$study_dir/"
cp demo/source_context/public_census/holdout/provenance/agency-checks.json "$study_dir/provenance/"
~~~

Pass only the corpus directory as source material to the reader. The default repository-only verification commands above also work without this copy.
