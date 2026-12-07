"""Replay both native table views and verify automatic and explicit scope, stale revisions and genuine coordinates."""

import hashlib
import tempfile
from pathlib import Path
from types import SimpleNamespace

import study

from demo.library_transfer.eval.financial_table_service import VerifiedTableRows
from demo.library_transfer.reader import DenseEncoder, Engine


def negatives(enc):
    checks = []
    with tempfile.TemporaryDirectory(prefix="verified-grid-test-") as tmp:
        base = Path(tmp)
        name = "demo.md"
        file = base / name
        pure = "# Demo\n| Metric | 2018 | 2019 |\n| Sales | 12 | 19 |\n| Earnings | 3 | 4 |\n"

        def mock(text):
            file.write_text(text)
            return SimpleNamespace(
                corpus=base,
                lines={name: text.splitlines()},
                digests={name: hashlib.sha256(text.encode()).hexdigest()},
                encoder=enc,
            )

        e = mock(pure)
        assert VerifiedTableRows.try_build(e, "unknown.md") is None
        checks.append("unknown file")
        with_grid = VerifiedTableRows.try_build(e, name)
        assert with_grid and not with_grid.has_trailing_prose
        try:
            assert with_grid.packet("sales", 900, with_grid.revision)["sources"]
            try:
                with_grid.packet("sales", 160, "wrong")
            except ValueError:
                pass
            else:
                raise AssertionError("Accepted stale requested digest")
            file.write_text(pure.replace("12", "120"))
            try:
                with_grid.packet("sales", 160, with_grid.revision)
            except ValueError:
                pass
            else:
                raise AssertionError("Accepted changed physical source")
        finally:
            with_grid.close()
        checks.extend(["pure known grid", "stale requested digest", "changed on-disk file"])
        try:
            VerifiedTableRows.try_build(e, name)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted a stale intake")
        checks.append("stale intake")
        markdown = "# Demo\n\nMetric | 2018 | 2019\n:--- | ---: | :---:\nSales | 12 | 19\nEarnings | 3 | 4\n"
        markdown += "".join(f"Other metric {n} | {n} | {n + 10}\n" for n in range(25))
        md = VerifiedTableRows.try_build(mock(markdown), name)
        assert md and md.header_line_numbers == (3,) and md.declared_header_line_numbers == (3,)
        assert md.declared_divider_line_number == 4 and md.data_line_numbers[0] == 5 and 4 not in md.data_line_numbers
        try:
            view = md.packet("sales increase", 64, md.revision)
            assert "L3 |" in view["text"] and any(s["start_line"] in md.data_line_numbers for s in view["sources"])
            assert all(
                markdown.splitlines()[s["start_line"] - 1][s["start_char"] : s["end_char"]] == s["text"]
                for s in view["sources"]
            )
            assert not md.packet("sales", 3, md.revision)["sources"]
            full = md.packet("sales", 900, md.revision)
            assert f"[{name}:L3-L{len(markdown.splitlines())}]" in full["text"]
        finally:
            md.close()
        checks.extend(
            [
                "declared divider and alignment",
                "unbordered Markdown cells",
                "blank lines and physical source offsets",
                "full headers and data required",
            ]
        )
        for kind, text in [
            (
                "overlong header",
                "| Metric | " + " ".join(["very"] * 120) + " | 2019 |\n|---|---|---|\n| Sales | 2 | 3 |\n",
            ),
            ("overlong data", "| Metric | 2019 |\n|---|---|\n| " + " ".join(["very"] * 120) + " | 3 |\n"),
        ]:
            mm = VerifiedTableRows.try_build(mock(text), name)
            assert mm
            try:
                assert mm.packet("sales", 48, mm.revision) == dict(text="", tokens=0, sources=[])
            finally:
                mm.close()
            checks.append(kind)
        for k, text in [
            ("ordinary prose", "# Demo\nThis is ordinary prose.\n"),
            ("delimited prose", "# Demo\n| Name | Section |\n| Policy | Rules |\n"),
            ("second grid", pure + "Prose\n| X | 2021 |\n| More | 5 |\n"),
            ("displaced grid", "# Demo\nLead paragraph\n" + pure.split("\n", 1)[1]),
        ]:
            assert VerifiedTableRows.try_build(mock(text), name, allow_trailing_prose=True) is None, k
            checks.append(k)
    return checks


def audit():
    out = study.root_for("native-financial-rows")
    d, qs = study.verify_seal(out)
    fixture = study.ROOT / d["fixture"]
    samples = study.read(fixture / "sample.json")["rows"]
    plan = study.read(out / "source-routing-plan.json")["plans"]
    counts = dict(cases=0, conditional160=0, whole900=0, sources160=0, sources900=0, defaultDeclinedMixed=0)
    with DenseEncoder("/private/tmp/library-typed-original-20261206.sqlite") as enc:
        engine = Engine(fixture / "corpus", enc)
        try:
            for s in samples:
                doc = s["document"]
                q = qs[s["id"]]
                assert VerifiedTableRows.try_build(engine, doc) is None
                explicit = VerifiedTableRows.try_build(engine, doc, allow_trailing_prose=True)
                assert explicit is not None and explicit.has_trailing_prose and explicit.revision == s["sourceSHA256"]
                counts["defaultDeclinedMixed"] += 1
                try:
                    for cap, expected, key in [
                        (160, q[plan[s["id"]]["route"]], "conditional160"),
                        (900, q["table_first900"], "whole900"),
                    ]:
                        got = explicit.packet(q["question"], cap, s["sourceSHA256"])
                        assert got == {k: expected[k] for k in ("text", "tokens", "sources")}, (s, cap)
                        counts[key] += 1
                        counts["sources" + str(cap)] += len(got["sources"])
                    counts["cases"] += 1
                finally:
                    explicit.close()
        finally:
            engine.close()
        cases = negatives(enc)
    study.write_once(
        out / "mcp-table-parity-v2.json",
        dict(
            counts=counts,
            negativeCases=cases,
            freezeSHA256=study.filehash(out / "freeze.json"),
            servingSHA256=study.filehash(Path(__file__).with_name("financial_table_service.py")),
            evidence="Exact text, count and every literal-source field in both conditional and full-table views.",
        ),
    )
    print(counts, cases)


if __name__ == "__main__":
    audit()
