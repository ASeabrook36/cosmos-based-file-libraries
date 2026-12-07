from decimal import Decimal
from pathlib import Path

from demo.library_transfer.verified_table_ops import operation as calc, packets, plan


def tbl(tmp_path):
    f=tmp_path/"x.tsv"
    f.write_text("City\tYear\tSales\nNorth\t2020\t12\nSouth\t2021\t18\nSouth\t2022\t24\n")
    return calc.Table.read(f)


def test_aggregates_and_receipt_include_nonmatches(tmp_path):
    t=tbl(tmp_path);expr=dict(op="sum",column=2,filters=[dict(column=0,operator="eq",value="South")])
    ans=calc.execute(t,expr)
    assert ans["answer"]==["42"] and ans["certificate"]
    receipt=ans["receipt"]; assert receipt["inspectedRows"]==[2,3,4] and receipt["matchingRows"]==[3,4]
    assert receipt["inputCells"]==[["R2C1","North"],["R3C1","South"],["R3C3","18"],["R4C1","South"],["R4C3","24"]]
    assert calc.execute(t,expr,{(2,0),(2,2)})["answer"]==["18"]
    assert not calc.execute(t,expr,{(2,0),(2,2)})["certificate"]
    assert calc.execute(t,{**expr,"op":"exec"})["answer"] is None


def test_extrema_count_and_identical_full_text(tmp_path):
    t=tbl(tmp_path); p=plan.Planner(t)
    for q,expected in (("What is the average sales?",["18"]),("Which city had the highest sales?",["South"]),
                       ("How many different cities are listed?",["2"])):
        expression=p.plan(q);a=calc.execute(t,expression)
        assert a["answer"]==expected,expression
        intervals=packets.complete_cells(t.spans,[(0,len(t.literal))])
        assert calc.execute(t,expression,intervals)==a
    assert calc.number("1,024.5%")== (Decimal("1024.5"),"%")
    assert calc.number("2.5km") is None
    assert packets.labeled(t)[0].startswith("Row 2. City: North; Year: 2020; Sales: 12")


def test_difference_nth_hidden_rows_and_nonuniform_units(tmp_path):
    t=tbl(tmp_path);pred=lambda y:[dict(column=1,operator="eq",value=y)]
    assert calc.execute(t,dict(op="difference",column=2,filters=pred("2022"),rightFilters=pred("2020")))["answer"]==["12"]
    assert calc.execute(t,dict(op="nth",column=0,index=2,filters=[]))["answer"]==["South"]
    a=calc.execute(t,dict(op="countRows",filters=[]),{(1,0)})
    assert a["answer"]==["1"] and not a["certificate"]
    t.rows[0][2]="$12"
    assert calc.execute(t,dict(op="sum",column=2,filters=[]))["answer"] is None
