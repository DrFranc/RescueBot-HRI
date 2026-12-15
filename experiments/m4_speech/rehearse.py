"""Scenario D. Real models and recordings, simulated devices, clock and transport."""
import argparse
import asyncio
import importlib
import os
from pathlib import Path
import numpy as np
import soundfile as sf
from common import ASSETS, NOISE, SEED, Trace, sha
from asr_engine import Engine
import audio_io
import config
from harness.check_victims import check
from mix_noise import mix
from preflight import run as preflight


def prepare_demo(demo, log):
    missing=demo/"missing"
    missing.mkdir(parents=True,exist_ok=True)
    if any(missing.iterdir()):
        raise ValueError("Missing-audio demo root must remain empty")
    low=demo/"lowsnr"
    source=ASSETS/"victim_audio"/"V01.wav"
    noise_path=NOISE/"machine.wav"
    clean=audio_io.load_wav(source)
    noise=audio_io.load_wav(noise_path)
    rng=np.random.default_rng(SEED)
    start=int(rng.integers(0,len(noise)-len(clean)+1))
    segment=noise[start:start+len(clean)]
    y=mix(clean,segment,0)
    path=low/"victim_audio"/"V01.wav"
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        old=audio_io.load_wav(path)
        if len(old)!=len(y) or np.max(np.abs(old-y))>1/32768+1e-7:
            raise FileExistsError("Different demo file exists: "+str(path))
    else:
        with path.open("xb") as out:
            sf.write(out,y,16000,format="WAV",subtype="PCM_16")
    log("demo_mix",seed=SEED,nominal_snr_db=0,offset=start,noise_hash=sha(noise_path),
        source_hash=sha(source),mixture_hash=sha(path),noise_kind="machine")
    return [("normal",ASSETS,"ok"), ("lowsnr",low,"low_snr_rejected"),
            ("missing",missing,"timeout_no_response")]


async def run(demo):
    log=Trace(ASSETS/"m4_logs","cpu",dict(real_models=True, mock_audio_sink=True,
              mock_sensors_clock=True,rosbridge=False,mic=False),"rehearsal")
    print(log.path,flush=True)
    engine=Engine("cpu",log)
    # Models stay resident. Only reload the configuration that binds the WAV root.
    player=audio_io.Output(log)
    prompt=await player.prewarm()
    if not preflight(engine,log,prompt/16):
        raise SystemExit("Preflight failed")
    cases=prepare_demo(demo,log)
    ok=True
    for label,root,expected in cases:
        os.environ["RESCUEBOT_ASSETS_DIR"]=str(root)
        importlib.reload(config)
        importlib.reload(audio_io)
        assert audio_io.victim_file("V01")==root/"victim_audio"/"V01.wav"
        r=await check(engine,log,"V01",player=player,expected=expected)
        log("rehearsal",case=label,expected=expected,**r)
        print(f'{label}  audio_status={r["status"]}  {r["elapsed_ms"]:.1f} ms  '
              f'M6={" -> ".join(r["m6"])}  GUI={r["gui"]}  M5={r["m5"]}  '
              f'pass={r["passed"]}',flush=True)
        ok &= r["passed"]
    if not ok:
        raise SystemExit("A case differed from the expected outcome. Keep its original log.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--demo-root",type=Path,default=Path(r"C:\rescuebot_assets_demo"))
    asyncio.run(run(p.parse_args().demo_root))
