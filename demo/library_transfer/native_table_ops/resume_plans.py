"""Replay original JSON-array preview coordinates after Python tuple conversion."""
import json
from pathlib import Path
from unittest.mock import patch
from demo.library_transfer.eval import study
from . import planning,prepare


def run():
    public=study.read(prepare.OUT/"previews.json")
    for uid,q in planning.inventory().items():
        expected=planning.preview(planning.table(q),q["title"])
        assert json.loads(json.dumps(expected))==public[uid]
    seal=study.read(prepare.OUT/"plan-lock.json")
    assert seal["code"]==study.filehash(Path(planning.__file__))
    assert seal["previews"]==study.filehash(prepare.OUT/"previews.json")
    assert seal["instructions"]==planning.RULES and seal["schema"]==planning.SCHEMA
    study.write_once(prepare.OUT/"plan-replay.json",dict(reason="Normalize tuple vs JSON-array representation of source sample coordinates during immutable replay. Every original byte, prompt, code file, argument schema and preview is unchanged; failure preceded any model request.",
                     original=study.filehash(prepare.OUT/"plan-lock.json"),adapter=study.filehash(Path(__file__))))
    with patch.object(planning,"freeze",lambda:None):planning.run()


if __name__=="__main__":run()
