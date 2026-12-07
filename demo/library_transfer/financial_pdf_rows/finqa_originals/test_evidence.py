from demo.library_transfer.financial_pdf_rows.finqa_originals.evidence import arguments,eval_key,key

def test_published_operands_need_original_label_amount_and_year():
    original="                                 2017      2016\nOperating profit                   12        34\n"
    src=dict(pre_text=[],post_text=[],table=[["","2017","2016"],["operating profit","12","34"]],
             qa=dict(program="divide(12, 34), multiply(#0, const_100)",gold_inds={"table_1":"profit"}))
    q=key(src,original)
    assert set(q["args"])==arguments("divide(12, 34)")
    assert eval_key(q,[(original.index("Operating"),len(original))])["allProgram"]
    assert not eval_key(q,[(original.index("Operating"),len(original))])["allProgramQualified"]
    assert eval_key(q,[(0,len(original))])["completeJoint"]
