"""A: CER, paired resampling by utterance and M5 intent stability."""
import argparse
from pathlib import Path
import re
import unicodedata
import numpy as np
from rapidfuzz.distance import Levenshtein
from common import NOISES, WORK, SEED, Trace, sha, read_rows, require_assets
from audio_io import load_wav
from asr_engine import Engine
from brain import Brain
from config import LOW_SNR_DB


class LocalRules:
    def choose(self, text, zones):
        return None


def norm(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).lower())


def bootstrap(paired, seed=SEED):
    """Resample utterance IDs, never treat denoise variants as independent."""
    data = np.array(paired, dtype=float)
    idx = np.random.default_rng(seed).integers(len(data), size=(3000, len(data)))
    means = data[idx].mean(axis=1)
    ci = np.quantile(means, [.025, .975], axis=0)
    return dict(n=len(data), means=data.mean(axis=0).tolist(), ci95=ci.tolist())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--device", default="cpu")
    args = p.parse_args()
    require_assets()
    mixes = read_rows(args.manifest, "mixture")
    expected = {(f"A{i:02d}", n, db) for i in range(1,31)
                for n in NOISES for db in (None,10,5,0)}
    if len(mixes) != len(expected) or {(m["sid"],m["noise"],m["nominal_db"]) for m in mixes} != expected:
        raise SystemExit("Incomplete or repeated mixture conditions")
    log = Trace(WORK, args.device, dict(seed=SEED, manifest_sha=sha(args.manifest),
                                     provisional_snr_db=LOW_SNR_DB), "A")
    engine = Engine(args.device, log)
    brain = Brain(cloud=LocalRules())
    results, clean_cache = {}, {}
    for m in sorted(mixes, key=lambda m: m["nominal_db"] is not None):
        sid, kind, db = m["sid"], m["noise"], m["nominal_db"]
        path = Path(m["path"])
        if sha(path) != m["sha256"]:
            raise ValueError(f"SHA mismatch {path}")
        x = load_wav(path)
        for denoise in (False, True):
            cached = (m["sha256"], denoise) in clean_cache
            if cached:
                rec = clean_cache[m["sha256"], denoise]
            else:
                rec = engine.file(x, denoise)
                if db is None:
                    clean_cache[m["sha256"], denoise] = rec
            ref, hyp = norm(m["reference"]), norm("".join(rec.segments))
            cer = Levenshtein.distance(ref, hyp) / len(ref)
            packet = brain.handle_asr(rec.payload("bench-"+sid))
            intent = [packet["action"],packet["params"]]
            same = db is None or intent == results[sid,kind,None,denoise]["intent"]
            row = dict(sid=sid, noise=kind, nominal_db=db, denoise=denoise, cer=cer,
                       reference=ref, transcript=hyp, status=rec.status, estimated_db=rec.snr_db,
                       intent=intent, matches_clean=same, rejected=not packet["validated"],
                       clean_reuse=cached, audio_hash=m["sha256"])
            results[sid,kind,db,denoise] = row
            log("A", **row)
    for kind in NOISES:
        for db in (None,10,5,0):
            paired = []
            for i in range(1,31):
                off, on = (results[f"A{i:02d}",kind,db,d] for d in (False, True))
                paired.append([off["cer"], on["cer"], on["cer"]-off["cer"],
                               off["matches_clean"], on["matches_clean"],
                               int(on["matches_clean"])-int(off["matches_clean"])])
            log("bootstrap", noise=kind, nominal_db=db,
                columns=["cer_off","cer_on","cer_delta","same_off","same_on","same_delta"],
                **bootstrap(paired))
    print(log.path)


if __name__ == "__main__":
    main()
