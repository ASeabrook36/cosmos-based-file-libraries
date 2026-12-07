import pytest

from demo.library_transfer.reader import Engine
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.reader.test_reader import TestEncoder
from demo.library_transfer.scoped.reader import DocumentEngine

from .engine import ARMS, RawReader


@pytest.fixture
def corpus(tmp_path):
    for title in ("West", "East"):
        parts = [f"# {title}"]
        for i in range(55):
            parts.extend(
                [
                    f"## Topic {i}",
                    f"The {title} log describes sample {i}: " + "distance margin measured over route " * 12,
                ]
            )
        (tmp_path / (title + ".md")).write_text("\n".join(parts))
    return tmp_path


@pytest.mark.parametrize("arm", ARMS)
def test_raw_source_fidelity_and_actual_file_local_ranking(corpus, arm):
    e = DocumentEngine(corpus, TestEncoder(), "East.md")
    r = RawReader(e)
    try:
        p = r.packet("Where is the route distance measured?", arm, 570)
        assert 0 < p["tokens"] == tokens(p["text"]) <= 570
        assert all(
            s["document"] == "East.md" and s["text"] in p["text"] and s["source_sha256"] == e.digests["East.md"]
            for s in p["sources"]
        )
        assert len({(s["document"], s["start_line"], s["start_char"]) for s in p["sources"]}) == len(p["sources"])
        assert e.atoms[r.wide[0].keys[0]].section != e.atoms[r.wide[0].keys[-1]].section
    finally:
        r.close()
        e.close()


def test_multiscale_uses_a_fixed_source_overlap_graph(corpus):
    e = Engine(corpus, TestEncoder())
    r = RawReader(e)
    try:
        for i, parents in enumerate(r.parents):
            assert parents
            for p in parents:
                assert i in r.children[p] and r.fine[i].doc == r.wide[p].doc
                assert set(r.fine[i].keys) & set(r.wide[p].keys)
        a = r.packet("East route margin", "raw_multiscale")
        assert a["text"] == r.packet("East route margin", "raw_multiscale")["text"]
    finally:
        r.close()
        e.close()
