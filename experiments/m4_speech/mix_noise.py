"""Create paired mixtures from human source recordings with a fixed SNR design."""
import math
import numpy as np
import soundfile as sf
from common import REC, NOISE, NOISES, SEED, WORK, Trace, lines, required, require_assets, sha
from audio_io import load_wav


def mix(x, noise, db):
    clean_power = float(np.mean(x.astype("float64")**2))
    noise_power = float(np.mean(noise.astype("float64")**2))
    if min(clean_power, noise_power) < 1e-12:
        raise ValueError("zero power in a source file")
    scale = math.sqrt(clean_power/noise_power/10**(db/10)) if db is not None else 0.
    y = x + scale*noise
    return y / max(1., float(abs(y).max())/.98)


def main():
    require_assets()
    scripts = lines("A.csv")
    required([REC/(r["id"]+".wav") for r in scripts] + [NOISE/(n+".wav") for n in NOISES])
    rng = np.random.default_rng(SEED)
    manifest = Trace(WORK, "offline", dict(seed=SEED, rate=16000), "manifest")
    folder = WORK / manifest.meta["run_id"]
    folder.mkdir()
    for row in scripts:
        src = REC/(row["id"]+".wav")
        x = load_wav(src)
        for kind in NOISES:
            nfile = NOISE/(kind+".wav")
            n = load_wav(nfile)
            if len(n) < len(x):
                raise ValueError(f"noise shorter than utterance: {nfile}")
            start = int(rng.integers(0, len(n)-len(x)+1))
            for db in (None, 10, 5, 0):
                audio = mix(x, n[start:start+len(x)], db)
                dst = folder / f"{row['id']}_{kind}_{db}.wav"
                sf.write(dst, audio, 16000, subtype="FLOAT")
                manifest("mixture", sid=row["id"], reference=row["text"], noise=kind,
                         nominal_db=db, start_sample=start, path=str(dst), sha256=sha(dst),
                         speech_hash=sha(src), noise_hash=sha(nfile))
    print(manifest.path)


if __name__ == "__main__":
    main()
