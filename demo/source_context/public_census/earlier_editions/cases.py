"""Source-only case specifications, selected before any retrieval or model answer."""

CASES = [
    (
        "E01",
        "routine",
        "Maine",
        "What July 1, 2021 resident population does the Census Bureau give for Maine in its 2022 estimates workbook?",
        [(22, "population2021")],
    ),
    (
        "E02",
        "base_vs_july",
        "Nevada",
        (
            "Using the Vintage 2022 population estimates, give Nevada’s April 2020 estimates base and "
            "its July 2020 population separately."
        ),
        [(22, "base"), (22, "population2020")],
    ),
    (
        "E03",
        "vintage",
        "Michigan",
        (
            "I have two Census releases for Michigan. What July 1, 2022 population did the 2022 release "
            "give, and what did the 2023 release give for that very same date?"
        ),
        [(22, "population2022"), (23, "population2022")],
    ),
    (
        "E04",
        "level_vs_rank",
        "Delaware",
        (
            "For Delaware in July 2023, what resident population and what national population rank "
            "appear in the 2023 change-and-rankings workbook?"
        ),
        [(23, "population2023"), (23, "rankPopulation2023")],
    ),
    (
        "E05",
        "annual_vs_cumulative",
        "Mississippi",
        (
            "In Vintage 2023, how much did Mississippi’s population change in people over the year "
            "ending July 1, 2023, and over the full period from the April 2020 base? Indicate gain or "
            "loss for each."
        ),
        [(23, "annualNumber"), (23, "cumulativeNumber")],
    ),
    (
        "E06",
        "rank_metric",
        "Utah",
        (
            "In the 2023 rankings, where did Utah rank nationally for July 2022 to July 2023 growth by "
            "percentage and by number of residents? Label the two ranks."
        ),
        [(23, "rankAnnualPercent"), (23, "rankAnnualNumber")],
    ),
    (
        "E07",
        "number_vs_percent",
        "Colorado",
        (
            "How much did Colorado gain or lose in the year from July 2022 to July 2023 according to "
            "the 2023 release? Report the change in people and as a percent to one decimal place."
        ),
        [(23, "annualNumber"), (23, "annualPercent")],
    ),
    (
        "E08",
        "annual_vs_cumulative",
        "Kentucky",
        (
            "The 2023 change table gives two percentages for Kentucky. What percentage change does it "
            "show for the last year, and what percentage change since the April 2020 estimates base? "
            "Round each to one decimal place."
        ),
        [(23, "annualPercent"), (23, "cumulativePercent")],
    ),
    (
        "E09",
        "release_vs_estimate",
        "Minnesota",
        (
            "According to the earlier of these two workbooks, how many Minnesota residents were "
            "estimated for July 1, 2022, and in what month and year was that workbook released?"
        ),
        [(22, "population2022"), (22, "release")],
    ),
    (
        "E10",
        "vintage",
        "Louisiana",
        (
            "What April 1, 2020 estimates base does each vintage report for Louisiana? Label the 2022 "
            "and 2023 publications."
        ),
        [(22, "base"), (23, "base")],
    ),
    (
        "E11",
        "missing_time",
        "New Hampshire",
        "Using just these two tables, what was New Hampshire’s resident population on October 1, 2022?",
        [],
    ),
    (
        "E12",
        "missing_measure",
        "Alaska",
        "What was the number of Alaska residents under age 18 on July 1, 2022 according to these workbooks?",
        [],
    ),
]
