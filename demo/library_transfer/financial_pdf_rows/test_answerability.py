from demo.library_transfer.financial_pdf_rows.answerability import evaluate, years

def test_periods_with_and_without_fy_prefix():
    assert years("FY2018 and FY 2021 or FY ’17; not 12020") == {2017,2018,2021}
    assert years("the 2015 and FY20 reports") == {2015,2020}

def test_matching_amount_without_the_printed_year_is_not_qualified():
    w=dict(row=1,address=("original",7),label=(20,25),value=(40,45),year=2018,yearSpan=(10,14),units=[[(2,9)]])
    assert evaluate({2018},[w],{("original",7): [(20,45)]}) == dict(labelValue=True,qualified=False,qualifiedEveryYear=False,qualifiedUnit=False,qualifiedUnitEveryYear=False)
    assert all(evaluate({2018},[w],{("original",7): [(2,45)]}).values())
