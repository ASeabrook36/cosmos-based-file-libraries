"""Exercise the released MCP on all 355 indexed statutory snapshots without an answering model."""

import argparse
import json
import random
import statistics
import tempfile
from pathlib import Path
from time import perf_counter_ns

from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.versioned_library import inventory_release, inventory_scope
from fli_demo.section_mcp import encoded

from .example_files import RECORDS, UPSTREAM, build
from .replay import session
from .service import Inventory, digest


def verify(upstream):
    old = RECORDS.parent / "inventory-scope"
    with tempfile.TemporaryDirectory(prefix="library-law-index-") as tmp:
        dest = Path(tmp)
        build(upstream, dest, full=True)
        originals = dest / "originals"
        source = dest / "connector.json"
        pin = digest(source.read_bytes())
        flags = ["--originals", str(originals), "--manifest", str(source), "--manifest-sha256", pin]
        catalog = json.loads(source.read_text())
        groups = {s["id"]: s for s in catalog["series"]}
        titles = {k: [s["title"]] for k, s in groups.items()}
        _, listings = session([("list_versions", dict(title=names[0])) for names in titles.values()], flags)
        actual = {r["seriesId"]: r for r in listings}
        openings = []
        per = []
        for k, group in groups.items():
            ls = actual[k]
            assert (
                ls["indexedRevisions"] == len(group["revisions"]) and ls["canonicalSource"] == group["canonicalSource"]
            )
            for got, ref in zip(ls["revisions"], group["revisions"], strict=True):
                assert got["revisionId"] == ref["id"] and got["sourceEditionDate"] == ref["sourceEditionDate"]
                openings.append(("open_version", {"address": got["address"]}))
                per.append((group, ref))
        _, headers = session(openings, flags)
        for result, (group, rev) in zip(headers, per, strict=True):
            source_bytes = (upstream / rev["document"]).read_bytes()
            text = source_bytes.decode()
            assert digest(source_bytes) == rev["sha256"] == result["revision"]["sha256"]
            assert result["seriesId"] == group["id"] and result["revision"]["source"] == rev["sourceURI"]
            assert result["text"] == text[result["startChar"] : result["endChar"]] == "".join(text.splitlines(True)[:4])

        # The prior study's question-side matcher passes the complete original title to this strict MCP.
        neutral = json.loads((old / "questions.json").read_bytes())
        routed = []
        for q in neutral:
            found = inventory_scope.match(q["question"], titles)
            assert len(found) == 1
            k = next(iter(found))
            dates = [v["sourceEditionDate"] for v in actual[k]["revisions"]]
            routed.append(
                dict(id=q["id"], series=k, dates=dates, value=inventory_release.requested(q["question"], dates))
            )
        # Compare to independent official labels only after every live stdio opening is complete.
        prior = json.loads((old / "reference-comparison.json").read_bytes())
        keys = {v["id"]: v for v in prior["rows"]}
        exceptions = {v["id"]: v for v in json.loads((old / "manual-format-audit.json").read_bytes())["rows"]}
        exact = corrected = 0
        for q in routed:
            exp = keys[q["id"]]["parsed"]
            q["strictOfficialMatch"] = all(v is not None and v == q["value"] for v in exp)
            corrected_value = exceptions.get(q["id"], {}).get("physicalValue")
            q["withPreviouslyAuditedFormatting"] = q["strictOfficialMatch"] or q["value"] == corrected_value
            exact += q["strictOfficialMatch"]
            corrected += q["withPreviouslyAuditedFormatting"]

        # Repeated local calls include all original content hash checks. No transport or embedding time.
        service = Inventory(originals, source, pin)
        order = sorted(groups) * 5
        random.Random(971).shuffle(order)
        times = []
        for key in order:
            before = perf_counter_ns()
            service.list_versions(series_id=key)
            times.append((perf_counter_ns() - before) / 1e6)
        footprints = [tokens(encoded(v)) for v in actual.values()]
        return dict(
            release=UPSTREAM,
            connectorSHA=pin,
            manifestBytes=source.stat().st_size,
            additionalEmbeddings=0,
            series=len(groups),
            distinctRevisions=len(headers),
            verifiedSourceHeaders=len(headers),
            sourceBytes=sum((upstream / rev["document"]).stat().st_size for _, rev in per),
            warmEnumerationMs=dict(
                n=len(times),
                p50=statistics.median(times),
                p95=statistics.quantiles(times, n=20)[18],
                includes=(
                    "Original bytes rehashed for every member, per call. Shared host, warmed OS cache; stdio excluded."
                ),
            ),
            modelVisibleListingTokens=dict(
                encoding="cl100k_base content",
                median=statistics.median(footprints),
                min=min(footprints),
                max=max(footprints),
            ),
            previousQuestions=len(neutral),
            strictOfficialValueMatches=exact,
            sourceReviewedFormattingMatches=corrected,
            scope=(
                "Engineering replay of the prior 69-question legal scope study. Its question-side bounded-title "
                "matcher supplies the full original title. No new model answers."
            ),
            questions=routed,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original_release", type=Path)
    p.add_argument("--save", type=Path)
    a = p.parse_args()
    r = verify(a.original_release)
    if a.save:
        if a.save.exists():
            old = json.loads(a.save.read_bytes())
            assert {k: v for k, v in old.items() if k != "warmEnumerationMs"} == {
                k: v for k, v in r.items() if k != "warmEnumerationMs"
            }
        else:
            a.save.write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "questions"}, indent=2))
