"""Interactive human recording helper, never launched by the automated checks."""
import argparse
from common import lines, NOISES, NOISE, REC
from config import VICTIM
import sounddevice as sd
import soundfile as sf

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("group", choices=["A","B","noise","victim"])
    p.add_argument("--device", type=int)
    a = p.parse_args()
    if a.group in ("A","B"):
        todo = [(REC, r["id"], r["text"]+" "+r["instruction"], 5 if a.group=="A" else 7)
                for r in lines(a.group+".csv")]
    elif a.group == "noise":
        todo = [(NOISE, n, "录制授权环境声，避免采集无关人员隐私", 15) for n in NOISES]
    else:
        todo = [(VICTIM, "V01", "模拟回应，例如「我在里面，门打不开。」", 3.5),
                (VICTIM, "V02", "模拟回应，例如「听得到，旁边还有一个人。」", 3.5)]
    for folder, ident, prompt, seconds in todo:
        folder.mkdir(parents=True, exist_ok=True)
        dst = folder/(ident+".wav")
        if dst.exists():
            print("保留已有文件", dst)
            continue
        while True:
            print(ident, prompt, f"录制 {seconds} 秒")
            key = input("回车开始录制，s 跳过，q 退出 ").lower()
            if key == "q":
                return
            if key == "s":
                break
            print("正在录制…", flush=True)
            x = sd.rec(round(16000*seconds), samplerate=16000, channels=1,
                       device=a.device, dtype="float32", blocking=True)
            peak = float(abs(x).max())
            print("录制结束，峰值", round(peak, 4))
            if peak == 0 or peak >= .999:
                print("无信号或可能削波，请调整麦克风后重录")
                continue
            choice = input("回车保存，r 重录，q 放弃并退出 ").lower()
            if choice == "q":
                return
            if choice != "":
                continue
            if not dst.exists():
                sf.write(dst, x, 16000, subtype="PCM_16")
            break

if __name__ == "__main__":
    main()
