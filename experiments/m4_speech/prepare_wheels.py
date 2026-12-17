"""Export matching Windows wheels from an existing pip cache, without downloading."""
import argparse
from email.parser import BytesHeaderParser
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile

from pip._vendor.packaging.tags import parse_tag, sys_tags
from pip._vendor.packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT/"host_app"/"m4_speech"/"requirements-lock.txt"


def local_wheel(path, wanted, supported):
    if not zipfile.is_zipfile(path):
        return None
    with zipfile.ZipFile(path) as archive:
        marker = next((x for x in archive.namelist() if x.endswith(".dist-info/WHEEL")
                       and x.count("/")==1), None)
        if not marker:
            return None
        read = lambda file: BytesHeaderParser().parsebytes(archive.read(file))
        meta = read(marker[:-5]+"METADATA")
        name, version = canonicalize_name(meta["Name"]), meta["Version"]
        if wanted.get(name)!=version:
            return None
        tag = next((t for t in read(marker).get_all("Tag") if parse_tag(t)&supported),None)
        if tag:
            return name, f"{name.replace('-','_')}-{version}-{tag}.whl"


def prepare(dest, cache):
    if sys.version_info[:2]!=(3,13) or sys.platform!="win32":
        raise ValueError("Run from the source Windows M4 Python 3.13 environment.")
    dest = dest.resolve()
    if dest.is_relative_to(ROOT) or (dest.exists() and any(dest.iterdir())):
        raise ValueError("Use an empty directory outside the repository.")
    wanted = {canonicalize_name(k):v for k,v in
              (s.split("==") for s in LOCK.read_text().splitlines() if s)}
    found = {}
    supported = set(sys_tags())
    for path in [*cache.rglob("*.whl"),*cache.rglob("*.body")]:
        try:
            wheel = local_wheel(path,wanted,supported)
        except (zipfile.BadZipFile, KeyError, TypeError, ValueError):
            continue
        if wheel and wheel[0] not in found:
            found[wheel[0]] = path,wheel[1]
    if found.keys()!=wanted.keys():
        raise ValueError(f"Missing wheels: {sorted(wanted.keys()-found.keys())}. Supply the complete offline cache.")
    dest.mkdir(parents=True,exist_ok=True)
    checksums = {}
    for name,(src,filename) in sorted(found.items()):
        out = dest/filename
        if out.parent!=dest or not filename.isascii() or "\\" in filename:
            raise ValueError("Invalid wheel name")
        shutil.copyfile(src,out)
        with out.open("rb") as f:
            checksums[filename] = hashlib.file_digest(f,"sha256").hexdigest()
        print(filename,out.stat().st_size,checksums[filename],flush=True)
    (dest/"sha256.json").write_text(json.dumps(checksums,indent=2)+"\n",encoding="ascii")
    print("Local wheels:",len(checksums),"network=False")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dest",type=Path,required=True)
    cli.add_argument("--cache",type=Path,default=Path.home()/"AppData/Local/pip/cache")
    options=cli.parse_args()
    prepare(options.dest,options.cache)
