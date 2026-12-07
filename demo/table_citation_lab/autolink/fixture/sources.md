# Independent automatic-retrieval holdout

The questions and answer keys were written from the source data before running retrieval. They include natural-language requests, explicit named columns, comparisons across records or files, duplicate configurations, and missing fields or years. The selections are purposeful. They do not estimate the prevalence of these questions in customer libraries.

The Gapminder package supplies 1,704 country-year observations. Its original TSV is retained in full. Each continent becomes one file, source-order values preserved. Readable column names and the statement of five-year coverage come from the package documentation. [Source TSV](https://raw.githubusercontent.com/jennybc/gapminder/main/inst/extdata/gapminder.tsv) · [Data dictionary and attribution](https://jennybc.github.io/gapminder/reference/gapminder.html)

The ggplot2 mpg dataset supplies 234 EPA fuel-economy records. The complete Rdatasets CSV is retained. One file per manufacturer contains all eleven data columns. The export's row numbers remain in the CSV and are used for offline grading only. Display labels describe the original columns, and the coverage sentence gives the two distinct model years in the CSV. [Source CSV](https://raw.githubusercontent.com/vincentarelbundock/Rdatasets/master/csv/ggplot2/mpg.csv) · [Data dictionary and EPA attribution](https://ggplot2.tidyverse.org/reference/mpg.html)

The projection script reproduces the files and answer keys offline. It performs no search and makes no model calls.
