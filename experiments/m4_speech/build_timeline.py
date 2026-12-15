"""Recreate the KST evidence timeline from version control and dated local records."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import subprocess
from common import ASSETS, HERE, ROOT, WORK

KST=timezone(timedelta(hours=9))


def timeline():
    rows=[]
    out=subprocess.check_output(["git","log","--format=%ct|%h|%s","origin/main..HEAD","--",
                                 "host_app/m4_speech","experiments/m4_speech"],cwd=ROOT,encoding="utf8")
    for line in out.splitlines():
        sec,commit,title=line.split("|",2)
        stamp=datetime.fromtimestamp(int(sec),KST)
        rows.append((stamp,title.replace("|"," / "),commit))
    for folder in (ASSETS/"victim_audio",ASSETS/"m4_logs",WORK,HERE/"selfcheck"):
        for path in folder.iterdir():
            if not path.is_file() or path.suffix not in (".jsonl",".json",".txt"):
                continue
            match=re.search(r"(2026121[5-8])[_-](\d{6})",path.name)
            if not match:
                continue
            stamp=datetime.strptime("".join(match.groups()),"%Y%m%d%H%M%S").replace(tzinfo=KST)
            name=path.name[:match.start()].strip("-") or path.stem[16:].strip("_")
            event=("自检 "+name) if folder.name=="selfcheck" else ("录音导出" if name=="conversion" else name+" 日志")
            rows.append((stamp,event,folder.name+"/"+path.name))
    md=["# M4 记录","","| 时间（KST） | 事件 | 证据（提交、日志或文件） |","|---|---|---|"]
    for stamp,event,where in sorted(rows):
        md.append(f"| {stamp:%Y-%m-%d %H:%M:%S} | {event} | `{where}` |")
    (HERE/"TIMELINE.md").write_text("\n".join(md)+"\n",encoding="utf8")
    print(len(rows),"events")


if __name__=="__main__":
    timeline()
