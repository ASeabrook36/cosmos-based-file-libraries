from contextlib import ExitStack

import pytest

from demo.library_transfer.allocator import CompactReader
from demo.library_transfer.eval.service_parity import client, expected_documents
from demo.library_transfer.raw_controls import ARMS, RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary


@pytest.mark.parametrize("strategy", [*ARMS, "compact"])
def test_mcp_strategy_matches_frozen_reader_in_library_and_file_scope(tmp_path, strategy):
    corpus = tmp_path / "library"
    for region, day in (("north", "Friday"), ("south", "Monday")):
        doc = corpus / region / "manual.md"
        doc.parent.mkdir(parents=True)
        paragraphs = [
            f"## Gauge {i}\nCalibration {i} is checked on {day} in {region}. "
            f"The regional supervisor signs register {i} and records the gauge reading."
            for i in range(28)
        ]
        doc.write_text(f"# {region.title()} Field Procedures\n\n" + "\n\n".join(paragraphs))
    metadata = {f"{s}/manual.md": {"title": f"{s.title()} Field Procedures"} for s in ("north", "south")}
    cache = tmp_path / "vectors.sqlite"
    query = "When is calibration 18 checked and who signs the register?"
    source = "south/manual.md"
    with ExitStack() as resources:
        enc = resources.enter_context(DenseEncoder(cache))
        library = ScopedLibrary(corpus, enc, metadata)
        resources.callback(library.close)
        call = resources.enter_context(client(corpus, strategy, cache))
        for doc in (None, source):
            engine = library.get_engine(doc)
            if strategy in ARMS:
                raw = RawReader(engine)
                resources.callback(raw.close)
                expected = raw.packet(query, strategy, 360)
            else:
                expected = CompactReader(engine).packet(query, 360)
            args = {"query": query, "max_tokens": 360}
            if doc is not None:
                args["document"] = doc
            served = call("search_library", args)["structuredContent"]
            assert served["evidence"] == expected["text"]
            assert served["evidenceTokens"] == expected["tokens"] <= 360
            assert served["documents"] == expected_documents(expected)
            if doc is not None:
                named = {"query": "Source: South Field Procedures. " + query, "max_tokens": 360}
                assert call("search_library", named)["structuredContent"] == served
                assert {s["document"] for s in served["documents"]} == {source}
        assert call("search_library", {"query": query, "document": "missing.md"})["isError"]
        revision = served["documents"][0]
        (corpus / source).write_text("A different snapshot")
        assert call("search_library", {"query": query, "document": source})["isError"]
        assert call("list_sections", revision)["isError"]
