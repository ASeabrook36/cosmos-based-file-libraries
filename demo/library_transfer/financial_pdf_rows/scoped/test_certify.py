from demo.library_transfer.financial_pdf_rows import physical
from demo.library_transfer.financial_pdf_rows.scoped.certify import certify

def labels(lines):
    return {"header":[0,lines[0].lo,lines[0].hi]}

def test_year_mapping_is_one_to_one_and_needs_two_physical_peers():
    text="                 2023       2022\nRevenue            12         99\nExpense             7         41\nEarnings            5         58\n"
    src=physical.lines(text); cs=certify(src,1,labels(src))
    assert [(c["year"],c["value"]) for c in cs]==[(2023,"12"),(2022,"99")]
    assert not certify(src[:3],1,labels(src[:3]))
    src=physical.lines(text.replace("2022","2023"))
    assert not certify(src,1,labels(src))

def test_currency_without_an_amount_is_distinct_from_a_printed_dash():
    from demo.library_transfer.financial_pdf_rows.scoped.verify import scalar
    assert scalar("$") is None and scalar("%") is None
    assert scalar("—")=="zero-dash" and scalar("($1,001)")=="1001"
