"""Offline Windows M4 deployment. The recording and model allowlist is deliberately closed."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT/"host_app"/"m4_speech"/"requirements-lock.txt"
SHARED = ("am.mvn", "config.yaml", "configuration.json", "model.pt")
FILES = (
    *("models/SenseVoiceSmall/"+s for s in (*SHARED,"tokens.json","chn_jpn_yue_eng_ko_spectok.bpe.model")),
    *("models/speech_fsmn_vad_zh-cn-16k-common-pytorch/"+s for s in SHARED),
    "victim_audio/V01.wav", "victim_audio/V02.wav", "m4_noise/machine.wav",
)


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def safe(base,name):
    p = base/name
    if p.resolve()!=base.resolve()/name:
        raise ValueError(f"Expected regular local paths, found a redirected file: {name}")
    return p


def describe(base,name):
    p = safe(base,name)
    if not p.is_file() or not p.stat().st_size:
        raise ValueError(f"Missing or empty file: {name}. Restore it from the original M4 assets.")
    return dict(path=name,bytes=p.stat().st_size,sha256=digest(p))


def verify(base):
    data = json.loads(safe(base,"manifest.json").read_text(encoding="utf8"))
    expected = data["files"]
    if (data["version"]!=1 or len(expected)!=len(FILES)
            or {item["path"] for item in expected}!=set(FILES)):
        raise ValueError("Unexpected asset list. Use a fresh pack_assets.ps1 export.")
    for row in expected:
        name = row["path"]
        if describe(base,name)!=row:
            raise ValueError(f"Size or SHA-256 mismatch: {name}. Recopy the original kit.")
    print("PASS source manifest",len(expected),"files",sum(r["bytes"] for r in expected),"bytes")
    return expected


def outside_repo(p):
    if p.resolve().is_relative_to(ROOT):
        raise ValueError("Choose a directory outside the repository.")


def copy_only(src,dst,rows):
    import shutil
    outside_repo(dst)
    # Fail before touching the target if an existing file differs.
    if src.resolve()==dst.resolve():
        raise ValueError("Source and destination must be different.")
    for row in rows:
        name = row["path"]
        target = safe(dst,name)
        if target.exists() and describe(dst,name)!=row:
            raise ValueError(f"Existing {name} differs. Choose a fresh destination and keep the original.")
    for row in rows:
        name = row["path"]
        target = safe(dst,name)
        if not target.exists():
            target.parent.mkdir(parents=True,exist_ok=True)
            with safe(src,name).open("rb") as inp, target.open("xb") as out:
                shutil.copyfileobj(inp,out,1024*1024)
        if describe(dst,name)!=row:
            raise ValueError(f"Copy verification failed: {name}. Check disk and retry with a new target.")
        print("verified",name,row["bytes"],row["sha256"],flush=True)


def pack(src,dst):
    if dst.exists() and any(dst.iterdir()):
        raise ValueError("Choose an empty -Dest, separate from the source.")
    rows = [describe(src,name) for name in FILES]
    copy_only(src,dst,rows)
    with (dst/"manifest.json").open("x",encoding="utf8") as out:
        json.dump(dict(version=1,files=rows),out,indent=2)
    verify(dst)
    print("PASS asset pack",dst)


def install_files(src,dst):
    copy_only(src,dst,verify(src))
    print("PASS installed assets",dst)


def check_wheels(path):
    sums = json.loads(safe(path,"sha256.json").read_text(encoding="ascii"))
    actual = {p.name for p in path.glob("*.whl")}
    if not actual or actual!=set(sums) or len(actual)!=len(LOCK.read_text().splitlines()):
        raise ValueError("Missing, extra or incomplete offline wheels. Restore the wheels folder.")
    for name in sorted(actual):
        if digest(safe(path,name))!=sums[name]:
            raise ValueError(f"Wheel SHA-256 mismatch: {name}. Recopy wheels from the source kit.")
    print("PASS offline wheel SHA-256",len(actual),flush=True)


def command(args):
    # Disable machine-specific pip indexes, configuration and the pip update probe.
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("PIP_","PYTHONPATH","PYTHONHOME"))}
    env.update(PIP_CONFIG_FILE=os.devnull,PIP_NO_INDEX="1",PIP_DISABLE_PIP_VERSION_CHECK="1",
               PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1")
    print(">",subprocess.list2cmdline(args),flush=True)
    subprocess.run(args,env=env,check=True)


def setup(src,dst,env_dir,wheels):
    hint = "Use Python 3.13 x64 and local ASCII asset/environment paths outside the repository."
    try:
        if sys.platform!="win32" or sys.version_info[:2]!=(3,13) or sys.maxsize<=2**32:
            raise ValueError("Unsupported Python or architecture")
        print("Base Python",sys.version.split()[0],sys.executable,flush=True)
        for path in (dst,env_dir):
            outside_repo(path)
            if not str(path.resolve()).isascii():
                raise ValueError(f"Non-ASCII destination: {path}")
        paths = [p.resolve() for p in (src,dst,env_dir,wheels)]
        if any(p.is_relative_to(q) for i,p in enumerate(paths) for j,q in enumerate(paths) if i!=j):
            raise ValueError("Choose four separate, non-nested directories for assets, source, venv and wheels.")
        hint = "Copy the complete kit. Use -From <kit>\\assets and its sibling wheels directory."
        verify(src)
        check_wheels(wheels)
        hint = "Use a new -EnvDir with enough disk space and Python 3.13 x64 with venv/ensurepip."
        python = env_dir/"Scripts"/"python.exe"
        existed = env_dir.exists() and any(env_dir.iterdir())
        if not existed:
            command([sys.executable,"-m","venv",str(env_dir)])
        if not (env_dir/"pyvenv.cfg").is_file() or not python.is_file():
            raise ValueError("Not a virtual environment. Existing files were not overwritten.")
        command([str(python),"-I","-c",
                 "import sys; assert sys.version_info[:2]==(3,13) and sys.prefix!=sys.base_prefix and sys.maxsize>2**32; print(sys.executable,sys.version)"])
        pip = [str(python),"-m","pip","--disable-pip-version-check"]
        hint = "Restore all locked cp313 Windows wheels. For a mismatched existing environment choose a fresh -EnvDir."
        if not existed:
            command([*pip,"install","--no-index","--no-cache-dir","--only-binary=:all:","--no-compile",
                     "--find-links",str(wheels),"-r",str(LOCK)])
        else:
            print("Checking existing venv without modifying packages.")
        command([*pip,"check"])
        command([str(python),"-I","-c",
                 "import importlib.metadata as md,sys,pathlib; "
                 "pairs=[line.split('==') for line in pathlib.Path(sys.argv[1]).read_text().splitlines()]; "
                 "mismatch=[name for name,want in pairs if md.version(name)!=want]; "
                 "assert not mismatch,mismatch; print('PASS pinned versions',len(pairs))",str(LOCK)])
        hint = "Check destination permissions and free space. Use a new -AssetsDir for conflicting files."
        install_files(src,dst)
        hint = "Install a Simplified Chinese desktop SAPI voice (language 804) and retry."
        command([str(python),"-c",
                 "from win32com.client.dynamic import Dispatch; voices=Dispatch('SAPI.SpVoice').GetVoices(); "
                 "tokens=[voices.Item(i) for i in range(voices.Count)]; "
                 "zh=[t.GetDescription() for t in tokens if '804' in t.GetAttribute('Language').split(';')]; "
                 "assert zh, 'No zh-CN SAPI voice'; print('PASS Simplified Chinese SAPI',zh)"])
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}\nNext: {hint}") from exc


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("pack","setup"))
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--dest",required=True,type=Path)
    parser.add_argument("--env-dir",type=Path)
    parser.add_argument("--wheelhouse",type=Path)
    opt = parser.parse_args()
    if opt.mode=="pack":
        try:
            pack(opt.source,opt.dest)
        except Exception as exc:
            raise SystemExit(f"ERROR: {exc}\nNext: verify the 13 source files and choose an empty -Dest.") from exc
    else:
        if opt.env_dir is None:
            parser.error("setup requires --env-dir")
        setup(opt.source,opt.dest,opt.env_dir,opt.wheelhouse or opt.source.resolve().parent/"wheels")
