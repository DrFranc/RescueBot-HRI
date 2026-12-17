"""Generate UTF-8 text prompts only. Human annotations live outside this folder."""
import csv
import json
from common import ROOT, SCRIPTS
from m6_arbitrator.arbitrator_core import DEFAULT_INQUIRY_TEXT


def prompts():
    data = json.loads((ROOT/"interfaces/zones.json").read_text(encoding="utf-8"))
    zones = [v["aliases"] for v in data["zones"].values()]
    destinations = [aliases[0] for aliases in zones]
    locations = [a for aliases in zones for a in aliases]
    actions = ["暂停", "继续", "返航", "急停", "查询状态", "紧急停止",
               "立刻停止", "马上停止", "紧急制动", "请报告当前状态",
               "请暂停巡检", "返回起点"]
    commands = [prefix + alias for prefix in ["去", "请前往"] for alias in locations] + actions
    pause = [f"去{locations[i % len(locations)]}，{['发现人员后汇报','完成后返航'][i//9]}"
             for i in range(18)] + ["暂停巡检，报告当前状态", "继续巡检，发现目标后暂停"]
    speech = [DEFAULT_INQUIRY_TEXT,
              "已触发最高级急停锁定，原因：voice_estop。请确认环境安全后在指挥界面手动复位。",
              "已收到。", "巡检已暂停。", "任务已恢复，正在返回入口。",
              "目标V01已记录求助线索，待人工核查", "目标V02未检测到有效回应，待核查",
              "语音不清晰，请重试", "正在建图，请稍候。", "前方通道受阻，等待新的任务。",
              "已到达指定位置。需要继续巡检吗？", "任务已取消，请确认下一步操作。"
              ] + [f"收到，正在前往{z}。" for z in destinations]
    assert (len(commands), len(set(pause)), len(speech)) == (30, 20, 15)
    return {"A": commands, "B": pause, "C": speech}


if __name__ == "__main__":
    SCRIPTS.mkdir(exist_ok=True)
    for key, texts in prompts().items():
        with (SCRIPTS/f"{key}.csv").open("w", newline="", encoding="utf-8-sig") as f:
            out = csv.writer(f)
            out.writerow(["id", "text", "instruction"])
            for i, text in enumerate(texts, 1):
                out.writerow([f"{key}{i:02d}", text,
                              {"A":"自然语速，首尾留环境声", "B":"逗号处停顿约 0.5 秒，末尾留 1.5 秒",
                               "C":"离线 TTS 播报文本，无需录制"}[key]])
        print(key, len(texts))
