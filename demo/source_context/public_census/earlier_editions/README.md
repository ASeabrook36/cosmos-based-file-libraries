# Earlier Census population workbooks

This twelve-question holdout uses the U.S. Census Bureau's original **Vintage 2022 resident-population estimates** workbook and **Vintage 2023 change and rankings** workbook. Both retain the publisher's file names, worksheet cells, merged headers and release dates. The author selected the questions from these original files before any retrieval or model answers. The corpus uses only the two projected workbooks. The separate CSVs and answer files support evaluation. [Vintage 2022 source table](https://www2.census.gov/programs-surveys/popest/tables/2020-2022/state/totals/NST-EST2022-POP.xlsx) · [Vintage 2023 source table](https://www2.census.gov/programs-surveys/popest/tables/2020-2023/state/totals/NST-EST2023-CHG.xlsx)

The questions cover an ordinary dated population estimate, estimates base versus July population, edition changes, population versus national ranking, annual versus cumulative change, count versus percent, release date versus estimate date, and two requests outside the tables' scope. Each positive claim links to exact original lines, including the state row and the printed header levels governing its column. [Questions](evaluation/questions.json) · [Expected facts and source quotations](evaluation/gold.json) · [Sealed manifest](evaluation/manifest.json)

The verifier read the original Excel package XML, resolved its shared strings and merged header ancestry, and checked the physical cell for each of the 19 positive facts. The 18 numerical facts also matched the independently published vintage-specific ALLDATA files. For ranks, the verifier ordered the 50 states and the District of Columbia on the requested measure. The date check reads the workbook's own release statement. Both originals declare their row-label column and header bands in the workbook. [Per-claim native cells and CSV checks](provenance/independent-gold-check.json) · [Original links and SHA-256 digests](provenance/sources.json)

From the repository root, reproduce the corpus projections, original-coordinate checks and sealed manifest with this local command. The input files are included.

```sh
.venv/bin/python demo/source_context/public_census/earlier_editions/seal.py \
  demo/source_context/public_census/earlier_editions
```
