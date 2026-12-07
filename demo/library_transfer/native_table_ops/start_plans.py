"""Initialize the isolated source-only working directory and preserve an earlier no-start trace."""
from pathlib import Path
from demo.library_transfer.eval import study
from . import prepare,resume_plans


def run():
    out=prepare.OUT
    with study.context(out,out.name):
        root=study.native.WORK
        case="plan/sol/7303e40d93ca88ce"
        src=root/"sessions"/case
        if not (root/"neutral").exists() and (src/"receipt.json").exists():
            attempts=[study.read(src/f"attempt-{i}.json") for i in (1,2,3)]
            assert all(v["returnCode"]==1 and v["completedTurns"]==0 for v in attempts)
            assert all(not (src/f"events-{i}.jsonl").read_bytes() for i in (1,2,3))
            assert all((src/f"errors-{i}.txt").read_text().strip()=="Error: No such file or directory (os error 2)" for i in (1,2,3))
            dst=root/"local-start-archive"/case
            dst.parent.mkdir(parents=True,exist_ok=True);assert not dst.exists()
            info={f.name:study.filehash(f) for f in src.iterdir() if f.is_file()}
            src.rename(dst)
            assert info=={f.name:study.filehash(f) for f in dst.iterdir() if f.is_file()}
            study.write_once(out/"local-start-archive.json",dict(case=case,files=info,attempts=attempts,
                             reason="Standard native preflight had not yet created the neutral working directory. All child processes exited before a native event or completed turn."))
        study.native.preflight()
    resume_plans.run()


if __name__=="__main__":run()
