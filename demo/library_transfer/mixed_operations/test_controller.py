from demo.library_transfer.mixed_operations import controller
from demo.library_transfer.mixed_operations.reader import CAP, OUT, load, questions, sources, tokens


def test_real_table_edition_and_plain_actions_across_both_libraries():
    for panel in "AB":
        docs = {d["id"]: d for d in sources(panel)}
        exercised = set()
        for q in questions(panel):
            r = load(OUT / panel / "bm25" / (q["id"] + ".json.gz"))
            assert "[H1]" in controller.prompt(q["question"], r, docs, True)
            for n, o in enumerate(r["offers"], 1):
                for action in o["specialized"]["actions"]:
                    if action in exercised:
                        continue
                    behavior = dict(
                        action=action,
                        hit=n,
                        answer="",
                        op="countRows",
                        column=-1,
                        orderBy=-1,
                        index=-1,
                        filters=[],
                        rightFilters=[],
                    )
                    evidence, trace = controller.execute(panel, r, docs, True, behavior)
                    assert trace["valid"] and evidence["tokens"] == tokens(evidence["text"]) <= CAP
                    if action in ("calculate", "list_editions"):
                        assert trace["receipt"] and evidence["text"].startswith(r["initial"]["text"])
                        generic, c = controller.execute(panel, r, docs, False, behavior)
                        assert not c["valid"] and generic == r["initial"]
                    exercised.add(action)
            base, trace = controller.execute(
                panel, r, docs, True, {"action": "finish", "hit": 0, "answer": "Source answer [S1]."}
            )
            assert base == r["initial"] and trace["finish"]
        assert exercised == {"whole", "nearby", "calculate", "list_editions"}
