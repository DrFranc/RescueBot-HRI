"""Verify balanced C trials, then reuse the original summary definitions."""
import sys
from pathlib import Path
from statistics import median
from common import HERE, lines, read_rows, sha
from aggregate import export_c, write
from run_tts_bench import abba


def run(path):
    rows=read_rows(path,"C")
    scripts=lines("C.csv")
    hot=[r for r in rows if not r["cold"]]
    cold=[r for r in rows if r["cold"]]
    order=[(mode,row["id"],rep) for mode,row,rep in abba(scripts)]
    if (len(rows)!=130 or not all(r["params"].get("abba") for r in rows)
            or [(r["mode"],r["sid"],r["repeat"]) for r in hot]!=order
            or {(r["mode"],r["sid"]) for r in cold}!={(m,r["id"]) for m in ("whole","split") for r in scripts[:5]}):
        raise ValueError("Invalid ABBA order or count")
    dest=HERE/"results"
    export_c(dest,path,rows,"_abba")
    pairs=[]
    for a,b in zip(hot[::2],hot[1::2],strict=True):
        whole,split=(a,b) if a["mode"]=="whole" else (b,a)
        pairs.append(dict(sid=a["sid"],repeat=a["repeat"],first=a["mode"],
                          whole_ms=whole["latency_ms"],split_ms=split["latency_ms"],
                          split_minus_whole_ms=split["latency_ms"]-whole["latency_ms"]))
    write(dest,"C_pairs_abba.csv",pairs)
    print(path.name,sha(path))
    for name in ("C_summary_abba.csv","C_components_abba.csv"):
        print((dest/name).read_text(encoding="utf-8-sig"))
    diffs=[p["split_minus_whole_ms"] for p in pairs]
    print("split faster",sum(d<0 for d in diffs),"of",len(diffs),"median delta ms",median(diffs))


if __name__=="__main__":
    run(Path(sys.argv[1]))
