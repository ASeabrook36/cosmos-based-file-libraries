from pathlib import Path

from demo.governing_passage_trial.reader_v2 import GoverningLibrary, display
from fli_demo.governing_passages import count


def reader(tmp_path):
    (tmp_path / "river.md").write_text(
        "# Blue River Protocol\n## Operation\n**4.1.** Dock clearances. At dusk a pilot "
        "must obtain a Harbor License from the custodian. Riders must stay in the launch.\n\n"
        "Clerks log arrival dates and vehicle serial numbers in the binder.\n\n"
        "Supervisors collect the logbook each weekend and check the signatures.\n\n"
        "## Definitions\n**7.2.** Defined terms. “**Harbor License**” means a blue seal that "
        "the steward issues each Monday. Stamps from another harbor are void.\n"
        "## Archived version\n“**Harbor License**” means a bell cast in iron.\n"
        "## Examples\n```text\n“**Contraband**” means a stack of plates.\n```\n"
        "## Calendar\nPilots may use the late departure slot, subject to [exceptions](#wind-rule).\n"
        "## Wind rule\nA launch may not leave if wind exceeds twenty knots.\n"
    )
    (tmp_path / "gray.md").write_text(
        "# Gray River Protocol\n## Operation\nA pilot must obtain a Harbor License too.\n"
        "## Definitions\n“**Harbor License**” means a green flag.\n"
    )
    return GoverningLibrary(tmp_path)


def unit(lib, name, phrase):
    return next(p for p in lib.units if p.name == name and phrase in p.text)


def test_nested_definition_in_middle_of_line_and_same_document_authority(tmp_path):
    lib = reader(tmp_path)
    try:
        seed = unit(lib, "river.md", "At dusk")
        wrong = unit(lib, "gray.md", "must obtain")
        selected = lib.select(
            [seed, wrong],
            "Under the Blue River Protocol, which Harbor License does a pilot need?",
            set(seed.keys() + wrong.keys()),
        )
        row, meta = next((r, m) for r, m in selected if m["type"] == "authored-definition")
        assert row["text"].startswith("“**Harbor License**”")
        assert row["start_char"] > 0 and row["right_clipped"] and "… " in display(row)
        assert all(r["document"] == "river.md" and "iron" not in r["text"] for r, m in selected)
        assert meta["authored"] and "contraband" not in lib.definitions["river.md"]
        assert lib.docs["river.md"].lines[row["start_line"] - 1][row["start_char"] : row["end_char"]] == row["text"]
    finally:
        lib.close()


def test_explicit_anchor_and_reverse_rule(tmp_path):
    lib = reader(tmp_path)
    try:
        for phrase, query, expected in [
            ("late departure slot", "Can a launch leave in wind, according to the exceptions?", "authored-anchor"),
            ("Defined terms.", "Which license does a pilot need at dusk?", "defined-term-used-in-rule"),
        ]:
            seed = unit(lib, "river.md", phrase)
            rows = lib.select([seed], query, set(seed.keys()))
            assert expected in {meta["type"] for _, meta in rows}
    finally:
        lib.close()


def test_cards_are_exactly_equal_and_mark_partial_sources(tmp_path):
    lib = reader(tmp_path)
    try:
        q = "Under the Blue River Protocol, which Harbor License does a pilot need at dusk?"
        p = lib.pair(q)
        left, right = p["nearby"], p["governing"]
        assert count(left["text"]) == count(right["text"]) == left["tokens"] == right["tokens"]
        for arm in (left, right):
            for r in arm["sources"]:
                assert display(r) in arm["text"]
                raw = lib.docs[r["document"]].lines[r["start_line"] - 1]
                assert raw[r["start_char"] : r["end_char"]] == r["text"]
    finally:
        lib.close()


def test_ambiguous_definitions_withhold(tmp_path):
    (Path(tmp_path) / "forms.md").write_text(
        "# Forms\n## Dispatch\nA Notice must accompany each parcel.\n"
        "## Definitions\n“**Notice**” means the cover letter.\n\n“Notice” means a dispatch stamp.\n"
    )
    lib = GoverningLibrary(tmp_path)
    try:
        seed = unit(lib, "forms.md", "accompany each")
        assert not lib.select([seed], "What is a Notice for this parcel?", set(seed.keys()))
    finally:
        lib.close()
