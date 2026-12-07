import hashlib

import pytest
import tiktoken

from fli_demo.governing_passages import EXTRA_TOKENS, GoverningLibrary, PassageServer, display


@pytest.fixture
def library(tmp_path):
    body = [
        "# Travel handbook",
        "## Definitions",
        "“Harbor Window” means the interval from low tide to dusk.",
        "",
        "## 2. Movement of boats",
        "### 2.1. Marsh crossing",
        "A punt crossing Alder Marsh must wait for the Harbor Window before the ranger can open the gate.",
        "",
        "### Exceptions",
        "A punt crossing Alder Marsh during a rescue can bypass the gate if a ranger is present.",
        "",
        "## 3. Training",
        "### Definitions",
        "“Harbor Window” means the two hours after a class begins.",
        "",
        "### Rescue drill",
        "A training class must wait for the Harbor Window before its rescue drill.",
        "",
        "## 4. Field notes",
        "River camps make observations of herons, egrets, grebes and pipits along the banks.",
        "",
        "Observers record the length of each watch on their slates at the river camps.",
        "",
        "A log entry includes weather, visibility, bird counts and the volunteer's initials.",
        "",
        "Night logbooks go to the steward on duty. Camp volunteers may carry a dry spare.",
        "",
        "Each river watch lasts an hour and begins at the sound of the first morning bell.",
        "",
        "Backup field guides are stored with the camp registry on the north pier.",
        "",
        "## 5. Gate maintenance",
        "Rangers use copper paint for routine maintenance of the western gate.",
        "",
        "## 6. Registration exceptions",
        "The exception to Section 5 permits cobalt paint during freezing weather.",
        "",
        "## 7. Unrelated exceptions",
        "The canoe exception is listed elsewhere. For other topics, see Section 5.",
        "",
    ]
    (tmp_path / "handbook.md").write_text("\n".join(body))
    (tmp_path / "other.md").write_text("# Neighbor handbook\n## Definitions\n“Harbor Window” means the next year.\n")
    reader = GoverningLibrary(tmp_path)
    yield reader
    reader.close()


def get(reader, fragment):
    return next(p for p in reader.units if fragment in p.text)


def test_definitions_follow_authored_scope_and_reject_unrelated_document(library):
    targets = list(library.candidates(get(library, "punt crossing Alder Marsh must")))
    assert any(kind == "definition" and "low tide" in dest.text for _, dest, kind, _ in targets)
    assert all("class begins" not in dest.text and dest.name == "handbook.md" for _, dest, _, _ in targets)
    drill = list(library.candidates(get(library, "before its rescue drill")))
    assert [p.text for _, p, k, _ in drill if k == "definition"] == [
        "“Harbor Window” means the two hours after a class begins."
    ]


def test_unique_local_exception_and_directional_numbered_reference(library):
    targets = list(library.candidates(get(library, "punt crossing Alder Marsh must")))
    assert any(kind == "scoped-exception" and "can bypass" in dest.text for _, dest, kind, _ in targets)
    targets = list(library.candidates(get(library, "copper paint for routine")))
    assert [p.text for _, p, k, _ in targets if k == "exception-cites-rule"] == [
        "The exception to Section 5 permits cobalt paint during freezing weather."
    ]


def test_ambiguity_and_explicit_scope_exclusions(tmp_path):
    p = tmp_path / "policy.md"
    p.write_text(
        "# Protocol\n## Definitions\n“Sample Cup” means glass.\n\n“Sample Cup” means enamel.\n\n"
        "For purposes of Section 2, “Night” means after dusk.\n\n"
        "## 2. Receipt\nThe courier returns the Sample Cup at Night.\n"
        "## 3. Retention\nThe courier stores the Sample Cup at Night."
    )
    lib = GoverningLibrary(tmp_path)
    try:
        assert not list(lib.candidates(get(lib, "stores the Sample Cup")))
        candidates = list(lib.candidates(get(lib, "returns the Sample Cup")))
        assert [(kind, term) for _, _, kind, term in candidates] == [("definition", "night")]
    finally:
        lib.close()


def test_pair_matches_exact_printed_tokens_preserves_coordinates_and_exposes_stdio(library):
    query = "When may the ranger open the Alder Marsh crossing gate for a punt?"
    timing = {}
    result = library.pair(query, timings=timing)
    assert timing.keys() == {"searchMs", "resolveMs", "nearbyPackingMs", "governingPackingMs", "matchMs"}
    assert result["relations"] and result["nearby"]["text"] != result["governing"]["text"]
    enc = tiktoken.get_encoding("cl100k_base")
    arms = [result[m] for m in ("nearby", "governing")]
    assert (
        len(enc.encode(arms[0]["text"])) == len(enc.encode(arms[1]["text"])) == arms[0]["tokens"] == arms[1]["tokens"]
    )
    for arm in arms:
        assert arm["sources"][: len(result["base"])] == result["base"]
        assert arm["text"] == "\n".join(map(display, arm["sources"]))
        extra = arm["sources"][len(result["base"]) :]
        assert len(enc.encode("\n".join(map(display, extra)))) <= EXTRA_TOKENS
        for s in arm["sources"]:
            doc = library.docs[s["document"]]
            assert s["source_sha256"] == hashlib.sha256("".join(doc.lines).encode()).hexdigest()
            assert s["text"] == doc.lines[s["start_line"] - 1].rstrip("\r\n")[s["start_char"] : s["end_char"]]
    for mode in ("nearby", "governing"):
        server = PassageServer(library, mode)
        assert server.call("search_passages", {"query": query}) == {"text": result[mode]["text"]}


def test_no_eligible_relation_returns_identical_cards(library):
    result = library.pair("Observations of grebes and egrets, river watch, volunteers logbook, bird counts")
    assert not result["relations"] and result["base"]
    assert result["nearby"] == result["governing"]
    assert len(result["nearby"]["sources"]) > len(result["base"])
    assert library.pair("zzzunknown")["nearby"]["text"] == ""


def test_unique_cross_document_markdown_target_and_no_filename_guess(tmp_path):
    (tmp_path / "manual.md").write_text(
        "# Manual\n## Dispatch\nHold couriers at the counter except as explained in "
        "[exceptions](notes.md#counter-exceptions).\n"
    )
    (tmp_path / "notes.md").write_text("# Notes\n## Counter exceptions\nUrgent deliveries use the east entrance.\n")
    lib = GoverningLibrary(tmp_path)
    try:
        (target,) = list(lib.candidates(get(lib, "Hold couriers")))
        assert target[1].name == "notes.md" and target[2] == "explicit-link"
    finally:
        lib.close()
