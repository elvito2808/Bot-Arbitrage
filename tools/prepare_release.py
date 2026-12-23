"""Non-root preparation of a reviewed Git commit, using local dependency caches.

Run only on a separate reviewed checkout. The root owner provisions an empty
slot at its final absolute path; no production files or credentials are copied.
"""
import argparse
import os
from pathlib import Path,PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile

BRANCH="feature/web-admin-dashboard"
REPOSITORY="https://github.com/elvito2808/Bot-Arbitrage"
SHA=re.compile("[a-f0-9]{40}")
def run(args,cwd):
    subprocess.run(args,cwd=cwd,check=True)
def git(checkout,*args):
    return subprocess.check_output(["/usr/bin/git",*args],cwd=checkout,text=True).strip()
def unpack(stream,dest):
    count=total=0
    with tarfile.open(fileobj=stream,mode="r|") as archive:
        for member in archive:
            p=PurePosixPath(member.name)
            if p.is_absolute() or any(x in (".","..") for x in p.parts) or not p.parts or any(x in (".git",".env","credentials","rpc.local.toml","readonly.env","metis-signing-key","kucoin-order","kucoin-uid") for x in p.parts):raise ValueError("Unsafe source archive")
            target=dest.joinpath(*p.parts)
            if member.isdir():target.mkdir(parents=True,exist_ok=True);continue
            if not member.isfile() or member.size>64*1024**2:raise ValueError("Only ordinary tracked source files allowed")
            count+=1;total+=member.size
            if count>30000 or total>1024**3:raise ValueError("Source archive limit")
            target.parent.mkdir(parents=True,exist_ok=True)
            with archive.extractfile(member) as f,target.open("xb") as out:shutil.copyfileobj(f,out)
            target.chmod(0o755 if member.mode&0o111 else 0o644)

def prepare(checkout,slot,expected,wheels,cache):
    if os.geteuid()==0:raise PermissionError("Do not build as root")
    if not SHA.fullmatch(expected) or slot.name!=expected or slot.is_symlink() or slot.stat().st_uid!=os.geteuid() or any(slot.iterdir()):raise ValueError("Use empty owned final release slot")
    if git(checkout,"rev-parse","HEAD")!=expected or git(checkout,"status","--porcelain") or git(checkout,"rev-parse","--abbrev-ref","HEAD")!=BRANCH:raise ValueError("Reviewed clean branch/SHA required")
    if git(checkout,"remote","get-url","origin") not in (REPOSITORY,REPOSITORY+".git"):raise ValueError("Unexpected origin")
    slot.chmod(0o755);web=slot/"web";bot=slot/"bot";web.mkdir();bot.mkdir()
    with subprocess.Popen(["/usr/bin/git","archive","--format=tar",expected],cwd=checkout,stdout=subprocess.PIPE) as proc:
        unpack(proc.stdout,web)
        if proc.wait()!=0:raise RuntimeError("Archive failed")
    for pattern in ("*.py","dex/**/*.py","kucoin/**/*.py","tools/*.py","dex/**/*.json","requirements.txt"):
        for f in web.glob(pattern):
            target=bot/f.relative_to(web);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,target)
    for base,name,requirements in ((bot,".venv",bot/"requirements.txt"),(web,".venv",web/"requirements.txt"),(web,".web-venv",web/"web/requirements.lock")):
        run(["/usr/bin/python3","-m","venv",str(base/name)],base)
        run([str(base/name/"bin/python"),"-Im","pip","install","--no-input","--no-index","--find-links",str(wheels),"--no-compile","-r",str(requirements)],base)
    frontend=web/"web/frontend"
    run(["/usr/bin/npm","ci","--offline","--ignore-scripts","--cache",str(cache)],frontend)
    run(["/usr/bin/npm","run","build"],frontend)
    import json
    (slot/"release.json").write_text(json.dumps({"sha":expected,"branch":BRANCH}))
    # Owner must seal after the builder exits; root checks content and file ownership before testing.

def main():
    parser=argparse.ArgumentParser()
    for name in ("checkout","slot","wheels","cache"):parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--sha",required=True);a=parser.parse_args()
    prepare(a.checkout.resolve(),a.slot.absolute(),a.sha,a.wheels.resolve(),a.cache.resolve())
if __name__=="__main__":main()
