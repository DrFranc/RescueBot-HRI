"""Offline pre-push review. Inspect Git objects, including files deleted before HEAD."""
import ast
from collections import Counter
from functools import lru_cache
import csv
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ASSETS = Path(os.environ.get("RESCUEBOT_ASSETS_DIR",r"C:\rescuebot_assets"))
SCOPE = ("experiments/m4_speech/","host_app/m4_speech/")
BASE = "origin/main"
MAX = 5_000_000
EXT = {".csv",".json",".jsonl",".txt",".md",".ps1",".py",".png"}
USER_DIR = re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+")
SECRET = re.compile(
    r"(?i)(?:\bgh[pousr]_[a-z0-9]{30,}|\bgithub_pat_[a-z0-9_]{22,}|\bsk-[a-z0-9_-]{20,}|"
    r"\bAKIA[A-Z0-9]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:api[_-]?key|access[_-]?token|password|secret|authorization)\b['" + '"' +
    r"]?\s*[:=]\s*['" + '"' + r"]?(?:Bearer\s+)?[\w.+/=-]{12,}|https?://[^/\s:@]+:[^/\s@]+@)")
FIELD = re.compile(r"""(?im)(?:^|[{\s,])['"]?(?:raw_text|transcript|rough)['"]?\s*[:=]""")
PUBLIC_DATA = {".md",".txt",".csv",".json",".jsonl"}


def normalized(value):
    return re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",value).lower())


def fingerprints():
    known = set()
    for name in ("A","B","C"):
        with (HERE/"scripts"/(name+".csv")).open(encoding="utf-8-sig") as f:
            known.update(normalized(r["text"]) for r in csv.DictReader(f))
    actual = set()
    def keep(s):
        if isinstance(s,str) and s.strip():
            actual.add(normalized(s))
    with (ASSETS/"m4_recordings"/"review.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            keep(row["rough"])
    n = 0
    for name in ("m4_experiments","m4_logs","m4_live"):
        paths = sorted((ASSETS/name).rglob("*.jsonl"))
        if not paths:
            raise ValueError(f"Missing private comparison logs: {name}")
        for path in paths:
            n += 1
            for line in path.open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                r = json.loads(line)
                keep(r.get("raw_text"))
                keep(r.get("transcript"))
                if r.get("event") in ("final_ready","final_published"):
                    keep(r.get("payload",{}).get("text"))
                if isinstance(r.get("finals"),list):
                    for item in r["finals"]:
                        if isinstance(item,dict):
                            keep(item.get("raw"))
                            keep(item.get("raw_text"))
    words = {s for s in actual-known if len(s)>=4}
    if not words:
        raise ValueError("No non-script comparison strings. Refusing a partial audit.")
    print("private JSONL files",n,"non-script recognition strings (4+ normalized chars)",len(words))
    print("Short common words and exact known scripts can coincide. Pattern checks do not prove anonymity.")
    return words

# Literal prompts were written before any test speech was recorded. Do not blanket-ignore
# the scripts directory. A new line, duplicate occurrence or changed file still gets scanned.
PROMPT_INPUTS = {SCOPE[0]+name:rev for name,rev in [
    ("make_scripts.py","dbb4326"),("scripts/A.csv","dbb4326"),("scripts/B.csv","dbb4326"),
    ("scripts/READING_SHEET.md","9d2cefe")]}


@lru_cache
def original_lines(path):
    return Counter(git("show",PROMPT_INPUTS[path]+":"+path).decode("utf-8-sig").splitlines())


def unreviewed(path,text):
    if path not in PROMPT_INPUTS:
        return text
    remaining=original_lines(path).copy()
    pending=[]
    for line in text.splitlines():
        if remaining[line]:
            remaining[line]-=1
        else:
            pending.append(line)
    return "\n".join(pending)


def inspect(path,data,words,history):
    problems=set()
    ext=Path(path).suffix.lower()
    if not path.startswith(SCOPE):
        problems.add("scope")
    if ext not in EXT or any(part.lower().startswith(".env") for part in Path(path).parts):
        problems.add("forbidden-type")
    if len(data)>MAX:
        problems.add("oversize")
        return problems,0
    if ext==".png" and data.startswith(b"\x89PNG\r\n\x1a\n"):
        if not data.endswith(b"IEND\xaeB\x60\x82"):
            problems.add("invalid-png")
        return problems,0
    try:
        text=data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return problems|{"unexpected-binary"},0
    if "\x00" in text or ext==".png":
        problems.add("unexpected-binary")
    count=len(USER_DIR.findall(text))
    if count and not history:
        problems.add("user-directory")
    if SECRET.search(text):
        problems.add("secret")
    if ext in PUBLIC_DATA and FIELD.search(text):
        problems.add("transcript-field")
    if ext==".csv" and {"transcript","raw_text","rough"} & set(text.partition("\n")[0].strip().lower().split(",")):
        problems.add("transcript-field")
    try:
        if ext==".json":
            json.loads(text)
        if ext==".jsonl":
            for line in text.splitlines():
                if line.strip():
                    json.loads(line)
        if ext==".py":
            ast.parse(text)
    except (SyntaxError,ValueError):
        problems.add("syntax")
    flat = normalized(unreviewed(path,text))
    if any(word in flat for word in words):
        problems.add("speech-match")
    return problems,count


def git(*args,stdin=None):
    return subprocess.run(["git",*args],cwd=ROOT,input=stdin,check=True,
                          stdout=subprocess.PIPE).stdout


def changes(commits):
    snapshots=[]
    problems=[]
    for commit in commits:
        # Compare each commit to its own merge base. A later deletion cannot mask old blobs.
        raw=git("diff","--raw","--no-ext-diff","--no-renames","--no-abbrev","-z",
                BASE+"..."+commit).split(b"\0")
        tree={}
        for header,name in zip(raw[::2],raw[1::2]):
            path=name.decode("utf8")
            _,mode,_,oid,status=header.decode("ascii").split()
            if not path.startswith(SCOPE):
                problems.append(f"{commit[:12]} outside allowed scope {path}")
            if status=="D":
                continue
            if mode not in ("100644","100755"):
                problems.append(f"{commit[:12]} unsupported file mode {mode} {path}")
                continue
            tree[path]=oid
        snapshots.append((commit,tree))
    return snapshots,problems


def read_blobs(oids):
    batch=lambda seq: "".join(oid+"\n" for oid in seq).encode("ascii")
    sizes=git("cat-file","--batch-check",stdin=batch(oids)).decode("ascii").splitlines()
    blobs={}
    load=[]
    oversize=b"x"*(MAX+1)
    for line in sizes:
        oid,kind,size=line.split()
        if kind!="blob":
            raise ValueError(f"Unexpected git object {oid}")
        if int(size)>MAX:
            blobs[oid]=oversize
        else:
            load.append(oid)
    stream=BytesIO(git("cat-file","--batch",stdin=batch(load)))
    for oid in load:
        actual,kind,length=stream.readline().split()
        if actual.decode()!=oid or kind!=b"blob":
            raise ValueError("Incomplete Git batch")
        blobs[oid]=stream.read(int(length))
        if stream.read(1)!=b"\n":
            raise ValueError("Incomplete Git object")
    return blobs


def examine(snapshots,blobs,words):
    issues=[]
    seen=set()
    checked={}
    used_paths=0
    occurrences=0
    current=0
    for index,(rev,tree) in enumerate(snapshots):
        history=index<len(snapshots)-1
        for path,oid in tree.items():
            key=path,oid,history
            if key not in checked:
                checked[key]=inspect(path,blobs[oid],words,history)
                reasons,_=checked[key]
                if reasons:
                    issues.append(f"{rev[:12]} {path} {','.join(sorted(reasons))}")
            count=checked[key][1]
            if not history:
                current+=count
            if (path,oid) not in seen:
                used_paths+=count
                seen.add((path,oid))
            occurrences+=count
    return issues,dict(commits=len(snapshots),head_files=len(snapshots[-1][1]),unique_blobs=len(blobs),
                       distinct_versions=len(seen),user_paths_distinct_versions=used_paths,
                       user_paths_all_snapshots=occurrences,user_paths_head=current,
                       max_bytes_or_lower_bound=max(map(len,blobs.values()),default=0))


def check_artifacts():
    """Read hashes and links on disk. Do not print transcripts or any matching lines."""
    errors=[]
    results=HERE/"results"
    rows=list(json.loads((results/"runs.json").read_text(encoding="utf8")).values())
    for name in ("estop_stream","estop_continuous","ptt_window"):
        rows.append(json.loads((results/(name+".json")).read_text(encoding="utf8")))
    for row in rows:
        with (ASSETS/"m4_experiments"/row["log"]).open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=row["sha256"]:
                errors.append("private run hash mismatch: "+row["log"])
    for base in SCOPE:
        for path in (ROOT/base).rglob("*.md"):
            for dest in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf-8-sig")):
                if "://" not in dest and not (path.parent/dest.split("#")[0]).exists():
                    errors.append(f"broken local link in {path.name}: {dest}")
    return errors


def main():
    if git("branch","--show-current").strip()!=b"feat/m4-speech":
        raise SystemExit("Expected feat/m4-speech")
    commits=git("rev-list","--topo-order","--reverse",BASE+"..HEAD").decode().splitlines()
    if not commits or commits[-1]!=git("rev-parse","HEAD").decode().strip():
        raise ValueError("No branch history found")
    print("LOCAL ONLY. No network. No rewrite.")
    print("base",BASE,git("rev-parse",BASE).decode().strip(),"audited HEAD",commits[-1])
    words=fingerprints()
    snapshots,problems=changes(commits)
    blobs=read_blobs(sorted({v for _,tree in snapshots for v in tree.values()}))
    issues,counts=examine(snapshots,blobs,words)
    problems.extend(issues)
    problems.extend(check_artifacts())
    for key,value in counts.items():
        print(f"{key}={value}")
    patch = git("log","--format=","-p","--no-ext-diff","--no-renames",BASE+"..HEAD","--",*SCOPE).decode("utf8")
    # Also reproduce the original estimate, which counted lines including diff context.
    profile=Path.home().name.casefold()
    matching_lines=sum(any(re.split(r"[\\/]+",x)[-1].casefold()==profile
                           for x in USER_DIR.findall(line)) for line in patch.splitlines())
    print("profile_lines_in_patch_including_context="+str(matching_lines))
    print("added_directory_occurrences="+str(sum(len(USER_DIR.findall(l)) for l in patch.splitlines() if l.startswith("+"))))
    print("removed_directory_occurrences="+str(sum(len(USER_DIR.findall(l)) for l in patch.splitlines() if l.startswith("-"))))
    print("Speech comparison omits only unchanged prompt lines up to their original multiplicity")
    print("at dbb4326 (generator and A/B scripts) or 9d2cefe (reading sheet).")
    print("Historical user directories are counted only. A match at HEAD is blocking.")
    print("Checked branch changes by commit, file types, modes, size, secret patterns, transcript fields,")
    print("normalized private strings, syntax, local links and seven source log hashes.")
    print("Scope: committed Git objects only. Check git status separately before any release.")
    for problem in sorted(set(problems)):
        print("issue",problem)
    print(f"issues={len(set(problems))}")
    return int(bool(problems))


if __name__=="__main__":
    sys.exit(main())
