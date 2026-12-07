import subprocess
import sys
import time
from . import prepare


def run():
    root=prepare.OUT
    prior=None
    while True:
        groups=0
        for q in (root/"responses/luna").glob("*"):
            if len(list(q.glob("*.json")))==6 and len(list((root/"responses/sol"/q.name).glob("*.json")))==6:groups+=1
        marker=(groups//4,(root/"final-grades.json").exists())
        if marker!=prior and groups>=4:
            subprocess.run([sys.executable,"-m","demo.library_transfer.native_table_ops.report"],check=True)
        prior=marker
        if marker==(8,True):return
        time.sleep(35)


if __name__=="__main__":run()
