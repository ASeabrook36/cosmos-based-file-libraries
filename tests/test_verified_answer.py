import json
import subprocess
from pathlib import Path

import pytest
from docx import Document

from fli_demo.file_library_import import build
from fli_demo.section_discovery import load_sections
from fli_demo.source_view import compact
from fli_demo.verified_answer import answer_html, present_answer, save_presentation


def packet(*sources):
    return {"kind": "source_passages", "sources": list(sources)}


def call(data, **overrides):
    return {
        "status": "completed",
        "result": {"structured_content": data, "content": [{"type": "text", "text": json.dumps(data)}]},
        **overrides,
    }


def trace(answer, calls):
    return {"question": "What is the charge?", "answer": answer, "calls": calls}


@pytest.fixture
def library(tmp_path):
    (tmp_path / "charges.md").write_text(
        "# Published fees\n\n| Route | Standard (EUR) | Special (EUR) |\n|---|---|---|\n| Pine | 18 | 44 |\n"
    )
    (tmp_path / "notes.md").write_text("# Notes\n\nNo applications on weekends.\n")
    sections = {s.document.name: s for s in load_sections(tmp_path)}
    return tmp_path, sections["charges.md"], sections["notes.md"]


def test_real_text_union_across_tool_calls_and_clickable_answer(library, tmp_path):
    corpus, t, prose = library
    a = trace(
        "It costs <44> [charges.md:L5]. See [notes.md:L3].",
        [call(compact(packet(t.evidence(3, 3)))), call(packet(t.evidence(5, 5), prose.evidence(3, 3)))],
    )
    save_presentation(corpus, a, tmp_path / "trace.json")
    default = a["tableCitations"]
    assert default["mode"] == "verified"
    assert [link["reference"] for link in default["binding"]["links"]] == ["charges.md:L5"]
    assert default["openings"] == [{"row": t.evidence(5, 5), "header": t.evidence(3, 3)}]
    assert a["answer"] == "It costs <44> [charges.md:L5]. See [notes.md:L3]."
    assert (tmp_path / "trace.html").read_text() == answer_html(a)
    assert '<a href="#source-1">charges.md:L5</a>' in answer_html(a)
    assert "&lt;44&gt;" in answer_html(a)
    assert "Standard (EUR)" in answer_html(a)
    literal = present_answer(corpus, a, verified=False)
    assert literal == {"mode": "literal", "binding": None, "openings": []}


def test_do_not_promote_omitted_or_inexact_sources(library):
    corpus, t, _ = library
    header, row = t.evidence(3, 3), t.evidence(5, 5)
    hidden = call(packet(header))
    hidden["result"]["content"][0]["text"] = '{"sources": [truncated'
    modified = call(packet(dict(header, text="| changed |")))
    for h in (
        hidden,
        modified,
        call(packet(header), status="failed"),
        call(packet(header), result={"structuredContent": packet(header)}),
        call(packet(dict(header, source_sha256="a" * 64))),
    ):
        assert not present_answer(corpus, trace("[charges.md:L5]", [h, call(packet(row))]))["openings"]
    assert not present_answer(
        corpus, trace("[charges.md:L5]", [call(packet(header, row)), call(packet(dict(row, source_sha256="a" * 64)))])
    )["openings"]


def test_prose_uses_no_files_and_table_uses_only_named_delivered_files(library, monkeypatch):
    corpus, t, p = library
    real = Path.read_bytes
    seen = []

    def read(p):
        seen.append(p.name)
        return real(p)

    monkeypatch.setattr(Path, "read_bytes", read)
    assert not present_answer(
        corpus, trace("No weekends [notes.md:L3].", [call(packet(t.evidence(3, 5), p.evidence(3, 3)))])
    )["openings"]
    assert seen == []
    assert (
        len(
            present_answer(corpus, trace("44 [charges.md:L5].", [call(packet(t.evidence(3, 5), p.evidence(3, 3)))]))[
                "openings"
            ]
        )
        == 1
    )
    assert seen == ["charges.md"]


def test_normal_host_discovers_untouched_office_originals_and_refuses_changed_file(tmp_path):
    originals = tmp_path / "originals"
    originals.mkdir()
    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    for r, values in zip(table.rows, [["Route", "Rate in EUR"], ["Pine", "44"]], strict=True):
        for c, v in zip(r.cells, values, strict=True):
            c.text = v
    doc.save(originals / "fees.docx")
    output = tmp_path / "published"
    build(originals, output)
    corpus = output / "corpus"
    (section,) = load_sections(corpus)
    n = next(i + 1 for i, s in enumerate(section.document.lines) if "Pine" in s)
    a = trace(f"44 [{section.document.name}:L{n}].", [call(packet(section.evidence(section.start, section.end)))])
    opened = present_answer(corpus, a, originals=originals)
    assert opened["openings"][0][0]["native"]["dataCells"][1] == {"address": "T1:R2C2", "text": "44"}
    assert "T1:R1C2 Rate in EUR" in answer_html({**a, "tableCitations": opened})
    # Imported libraries often keep their originals in a sibling directory inside the library root.
    originals.rename(output / "originals")
    assert present_answer(corpus, a)["openings"] == opened["openings"]
    (output / "originals" / "fees.docx").write_bytes(b"replacement")
    changed = present_answer(corpus, a)
    assert not changed["openings"] and "Office originals" in changed["unavailable"]


def test_normal_answer_entrypoint_binds_by_default_without_a_second_model_call(library, monkeypatch, tmp_path):
    corpus, table, _ = library
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import ask_file_library

    received = call(packet(table.evidence(3, 5)))
    answer = "It is 44 [charges.md:L5]."
    events = [
        {"type": "thread.started", "thread_id": "local-test"},
        {
            "type": "item.completed",
            "item": {"type": "mcp_tool_call", "server": "section_library", "tool": "search_passages", **received},
        },
        {"type": "item.completed", "item": {"type": "agent_message", "text": answer}},
        {"type": "turn.completed", "usage": {"input_tokens": 40, "output_tokens": 10}},
    ]
    prompts = []

    def complete(command, **kwargs):
        prompts.append((command[: command.index("-C")], kwargs["input"]))
        return subprocess.CompletedProcess(command, 0, "\n".join(json.dumps(event) for event in events), "")

    monkeypatch.setattr(ask_file_library, "check_login", lambda: None)
    monkeypatch.setattr(ask_file_library.subprocess, "run", complete)
    args = (corpus, "library", "gpt-6-luna", "What is the fee?")
    default = ask_file_library.run(*args, tmp_path / "default")
    literal = ask_file_library.run(*args, tmp_path / "literal", verified=False)
    assert len(prompts) == 2 and prompts[0] == prompts[1]
    assert default["evidenceCalls"] == literal["evidenceCalls"] == 1
    assert default["answer"] == literal["answer"] == answer
    assert default["usage"] == literal["usage"]
    assert default["tableCitations"]["openings"] == [{"row": table.evidence(5, 5), "header": table.evidence(3, 3)}]
    assert (tmp_path / "default" / "trace.html").is_file()
    assert not (tmp_path / "literal" / "trace.html").exists()
    assert json.loads((tmp_path / "default" / "trace.json").read_text()) == default


def test_symlink_snapshot_cannot_be_promoted(library):
    corpus, table, _ = library
    trace_data = trace("[charges.md:L5]", [call(packet(table.evidence(3, 5)))])
    file = corpus / "charges.md"
    moved = file.rename(corpus / "outside.txt")
    file.symlink_to(moved)
    assert not present_answer(corpus, trace_data)["openings"]
