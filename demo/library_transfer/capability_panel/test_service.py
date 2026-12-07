import hashlib
import json
from types import SimpleNamespace

import pytest

from demo.library_transfer.capabilities.manifest import SourceMap

from . import service


def test_file_claims_do_not_create_region_actions_or_free_retries(tmp_path):
    name = "guide.md"
    original = "# Guide\n## Rates\n| Code | 2025 |\n| --- | --- |\n| A | 55 |\n## Exceptions\nOther terms apply.\n"
    (tmp_path / name).write_text(original)
    revision = hashlib.sha256(original.encode()).hexdigest()
    mapped = SourceMap(name, original, revision=revision)
    bank = {}
    for hit, line in (("H1", 5), ("H2", 7)):
        choices = {}
        for offer in mapped.offers(line, line):
            packet = mapped.open(offer["handle"], offer["anchorLine"], service.READ_CAP)
            choices[offer["kind"]] = {"packet": {k: packet[k] for k in ("text", "tokens", "sources")}}
        bank[hit] = choices
    kinds = {hit: list(service.KINDS) for hit in bank}
    assert "table" in service.menu("filewide", bank, kinds).splitlines()[-1]
    assert "table" not in service.menu("regionwide", bank, kinds).splitlines()[-1]
    manifest = tmp_path / "bank.json"
    manifest.write_text(json.dumps({"corpus": str(tmp_path), "queries": {"Q": {"openingTokens": 50, "hits": bank}}}))
    for arm in (*service.ARMS, *service.SUPPLEMENT):
        folder = tmp_path / ("Q-" + arm)
        folder.mkdir()
        p = service.Proxy(SimpleNamespace(arm=arm, ledger=folder / "source.jsonl", socket=manifest))
        with pytest.raises(ValueError, match="unavailable"):
            p.call("read_source", {"hit": "H2", "kind": "table"})
        assert "| Code | 2025 |" in p.call("read_source", {"hit": "H1", "kind": "table"})["text"]
        with pytest.raises(ValueError, match="two read attempts"):
            p.call("read_source", {"hit": "H2", "kind": "nearby"})
    (tmp_path / name).write_text(original.replace("55", "99"))
    folder = tmp_path / "revised" / "Q-static"
    folder.mkdir(parents=True)
    p = service.Proxy(SimpleNamespace(arm="static", ledger=folder / "source.jsonl", socket=manifest))
    with pytest.raises(ValueError, match="revision changed"):
        p.call("read_source", {"hit": "H1", "kind": "table"})
