from demo.library_transfer.filing_scope.policy import resolve


DOCS = [
    dict(id="ACMERAIL_2020_10K",company="Acme Rail Corporation",period="2020",kind="10k"),
    dict(id="ACMERAIL_2021_10K",company="Acme Rail Corporation",period="2021",kind="10k"),
    dict(id="ACMERAIL_2021Q2_10Q",company="Acme Rail Corporation",period="2021",kind="10q"),
    dict(id="ACMERAIL_2021Q3_10Q",company="Acme Rail Corporation",period="2021",kind="10q"),
    dict(id="ACMERAIL_2021_8K_dated-2022-04-26",company="Acme Rail Corporation",period="2021",kind="8k"),
    dict(id="ACMERAIL_2022_8K_dated-2022-07-01",company="Acme Rail Corporation",period="2022",kind="8k"),
    dict(id="NORTHWIND_2021_annualreport",company="Northwind",period="2021",kind="10k_annualreport"),
]


def test_issuer_only_including_unspaced_filename_and_uncertain_scope():
    for mode in ("issuer","primary","filename"):
        assert resolve("How much cash did Acme Rail have in 2021?",DOCS,mode)[0]==list(range(6))
    assert resolve("Compare Acme Rail and Northwind",DOCS)[0] is None
    assert resolve("Was revenue higher last year?",DOCS)[0] is None
    assert resolve("What does Northwind’s 2021 annual report say?",DOCS)[0]==[6]


def test_filing_year_differs_from_metric_year():
    q="Find 2020 revenues in Acme Rail's FY2021 annual report."
    assert resolve(q,DOCS)[0]==[1]
    assert resolve(q,DOCS,"issuer")[0]==list(range(6))
    q="According to the Acme Rail 10-K, what were the 2021 revenues?"
    assert resolve(q,DOCS)[0]==[0,1]
    assert resolve(q,DOCS,"anyYear")[0]==[1]
    assert resolve("What is in Acme Rail's reports for 2020 and 2021?",DOCS)[0]==[0,1,2,3,4]
    assert resolve("Acme Rail's 10-K for the fiscal year ended December 31, 2021",DOCS)[0]==[1]


def test_explicit_quarter_and_graceful_fallback():
    assert resolve("According to the Q2 of FY2021 quarterly report from Acme Rail?",DOCS)[0]==[2]
    ids,trace=resolve("From the 2010 10-Q of Acme Rail",DOCS)
    assert ids==[2,3] and "filingYears had no matching document" in trace["fallback"]


def test_actual_release_date_and_fiscal_period_are_independent():
    q="What did Acme Rail's 8-K filing dated 26th April 2022 disclose?"
    ids,trace=resolve(q,DOCS)
    assert ids==[4] and trace["dates"]==["2022-04-26"] and trace["filingYears"]==[]
    assert resolve("What was in the July 1, 2022 8-K for Acme Rail?",DOCS)[0]==[5]
    assert resolve("In Acme Rail's 8-K, what was the balance on July 1, 2022?",DOCS)[0]==[4,5]


def test_filename_scope_does_not_use_external_form_name_or_period():
    docs=[dict(id="LONGRAIL_2022_10K",company="Western Freight",kind="10q",period="2019")]
    assert resolve("Western Freight 2019 10-Q",docs)[0]==[0]
    assert resolve("Western Freight 2019 10-Q",docs,"filename")[0] is None
    eligible,trace=resolve("Long Rail 2022 10-K",docs,"filename")
    assert eligible==[0] and trace["fallback"]==[]


def test_missing_catalog_rows_and_literal_conjunction():
    docs=[dict(id="SONS_SONS_2021_10K",company="Sons & Sons"),dict(id="SONS_SONS_2020_annualreport"),
          dict(id="RANGER_8K_dated_2021-11-20")]
    assert resolve("Sons and Sons 2020 annual report",docs)[0]==[1]
    assert resolve("What did S'n'S report?",docs)[0]==[0,1]
    assert resolve("Was the SS figure correct?",docs)[0] is None
    assert resolve("Ranger's 8-K filed on 2021-11-20",docs)[0]==[2]


def test_only_source_printed_acronyms_and_ambiguous_issuer_fallback():
    docs=[dict(id="QRSCHEM_2022_10K",company="QRS Chemical"),
          dict(id="NORTHMILLS_2022_10K",company="North Mills")]
    assert resolve("Did QRS make a profit?",docs)[0]==[0]
    assert resolve("Did QRS make a profit?",docs,"filename")[0] is None
    assert resolve("Did NM make a profit?",docs)[0] is None
    docs.append(dict(id="QRSPOWER_2022_10K",company="QRS Power"))
    assert resolve("Did QRS make a profit?",docs)[0] is None
    assert resolve("Did QRS Chemical make a profit?",docs)[0]==[0]
