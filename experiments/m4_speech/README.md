# M4 实验与录音说明

模拟模式检查的是 11000 ms 硬预算，10500 ms 是真实声卡的验收线。

## 先看结果

[证据索引](EVIDENCE.md) 汇总本机实测、模拟测试与尚未覆盖的边界。[程序启动和演示](../../host_app/m4_speech/RUNNING.md) 包含场景 D、E 与真实声卡检查。正式统计仅使用完整轮次，首次 R1 超线记录和主动中断的 C 日志均保留。

## 手机录音与复核

本轮按本人要求取消闲聊噪声，只测机器声、模拟风噪。手持手机录音，AAC 压缩，手机是否启用自动增益或降噪未知，句尾与功率估计可能受到影响。相同说话人，单次采集，无法外推到多人现场。

~~~powershell
# 在仓库根目录运行
$py='C:\rescuebot_envs\m4\Scripts\python.exe'
$env:RESCUEBOT_ASSETS_DIR='C:\rescuebot_assets'
$e='experiments/m4_speech'
& $py -B -X utf8 "$e/ingest_takes.py" --review 'C:\rescuebot_assets\m4_raw\reviewed_20261215_v2.json'
~~~

该命令复现本次已核对的录音。优先用已安装的 PyAV，当前 Windows CPython 3.13 也可从本机缓存临时加载 SHA-256 匹配的 PyAV 16.0.1，无需联网。空目录首次生成 m4_recordings、m4_noise。重跑只写 m4_logs 下当次审计文件夹的 new_import，原件和既有录音不覆盖。

- `m4_raw` 内 take1 含 30 条 A 与 19 条 B，take2 的 7–22 秒、40–55 秒分别取机器声与模拟风噪，其他部分不入实验。take3 含重录 A12、补录 B09 和新 V01。初版 A12 留在 rejected。review.csv 保留粗转写差异，参考始终为 A.csv 与 B.csv。11 处非零 CER 未剔除，不把模型转写用作参考。
- [朗读稿](scripts/READING_SHEET.md) 已按本人要求取消闲聊。新采集时不带 --review，先核对 automatic.csv。能量包络每帧 20 ms，首 5 秒能量的 20 分位数作噪声底，取高于底噪 12 dB 且连续至少 60 ms 的区间。间隔不小于 1.8 秒才断句，组间静音至少 5 秒。数量不合时停止，需逐句授权复核。此次开头未留足 5 秒纯静音，手持噪声和短句间隔造成粘连，使用经授权的哈希绑定时间表，保留自动结果。
- 先由 Codex 按波形能量标注句尾，未经第二人标注，再调用模型。ends.csv 保留 energy_v1 自动句尾、波形核对句尾 reviewed_end_ms 和停顿区间。复查图后修订了 B07 与 B18 的停顿位置，未改句尾。先前表和图保留，B 第一版用 waveform_review 下的表，新版从中继承句尾和停顿标记。contact_sheet_B.png 的绿色竖线为复核句尾，虚线为能量法估计，橙色为停顿近似区间。自动估计可能把手持摩擦算成人声，复核也有约一帧或更多的误差。句内几乎连读时停顿位置只作近似。
- 16 kHz 单声道 PCM16，不补零、不加长尾部、不删除短尾样本。V01 曾为 4.92 秒，已移至 victim_audio/archive/20261215-230933。controls.py 按旧日志指纹查找原录音。本次 2.98 秒 V01 是另一次完整回答。V02 仍为 3.82 秒。

## 最新复现命令

沿用上面的 PowerShell 变量。原始 JSONL 只保存在本机资产目录。命令会生成新的记录，汇总时核对日志名和 SHA-256。

~~~powershell
$work=Join-Path $env:RESCUEBOT_ASSETS_DIR 'm4_experiments'
& $py -B -X utf8 "$e/run_estop_stream.py"
& $py -B -X utf8 "$e/run_estop_stream.py" --continuous
& $py -B -X utf8 "$e/resegment_b.py"
& $py -B -X utf8 "$e/continuous_b.py"
& $py -B -X utf8 "$e/explain_continuous.py"
& $py -B -X utf8 "$e/run_ptt_window.py"
& $py -B -X utf8 "$e/report_vad_v2.py" "$work/Bv2-20261216-000612-ddc96e7c.jsonl"
& $py -B -X utf8 "$e/rescore_a.py"
~~~

- 急停脚本对比同一段转写上的两种噪声参考，另以连续回放检查短片段的观察窗口。run_ptt_window.py 用 5 条原声模拟按住和松开 F8，覆盖 12 种前后留声组合。真实按键和声学回声另测。
- B-v2 在原标注基础上重新解码，不补零。窗口结束于下一句前 300 ms、复核句尾后 3 s 或原录音末尾，取最早者。B09 来自补录，同一文件的下一句是 V01。
- B 每 100 ms 送入一块，按实际时间交替测 300 与 800 ms。逗号内切分与尾段是否完整分开计数。判停未结束或尾部不足判停值加 1 s 且无尾段输出时记为删失。延迟只统计有后半句输出的记录。
- B 的整句期望取 M5 本地规则结果。逐段调用 M5，记录放行后的动作序列。连续回放是主结果。explain_continuous.py 用原 Bcontinuous 日志逐段比对时序、状态和转写，只导出动作与信号统计。逐句窗口用于补充分析删失。
- A 通过 results/runs.json 固定原始日志，按清单校验混音及源文件。重复原声只算一份。逐句 CER 和总编辑数除以 136 字并列。动作正确要求放行且动作参数与脚本一致，5 条急停另走 M6 关键词。
- 本轮未重新混音或跑 A 的 ASR。旧版生成顺序为 mix_noise.py、run_asr_bench.py 加清单路径、run_vad_bench.py 加旧 ends.csv。旧图可用 plot_m4.py 加 --a、--b、--c、--d 四份完整 JSONL 路径重建。
- B 重新回放后，报告命令改用该次输出的 Bv2 文件名。原图和新版图在 results 中并列。

## 真实声卡检查

以下命令会外放。先运行 `& $py -m sounddevice`，把 13 换成当前输出设备。数字来自本机 Star Y360 的 WASAPI 端点。

~~~powershell
& $py -B -X utf8 "$e/run_tts_bench.py" --play --abba --output-device 13
& $py -B -X utf8 "$e/report_abba.py" "$work/Cabba-20261216-001316-d44651cd.jsonl"
& $py -B -X utf8 "$e/run_interrupt_bench.py" --play --output-device 13
& $py -B -X utf8 "$e/harness/check_victims.py" --real-device --trials 5 --output-device 13
~~~

- C 先各测 5 次独立进程冷启动，另测 15 句各 4 遍热启动。固定随机种子，以相同句子配对测整句和分句，轮换先后次序。首块写入包含打开播放流的开销。
- C 重测后把报告命令的 Cabba 文件名换成本次输出。旧版分块顺序仍可用不带 --abba 的命令复现。
- D 分取消、替换、急停三类各注入 20 次，记录旧流停止时间。回声对照需另加 --echo-mic，本人在场且环境适宜时才按回车。此项不在自动自检内。
- R1 按 V01、V02 交替，任一条超出 10500 ms、超时、最终句数量或台账异常均停止。设备、总线与声学证据边界见 [证据索引](EVIDENCE.md)。
- 全套静默自检用 `& $py -B -X utf8 "$e/check_stage.py" manual`。每组少于 40 条不报 P95。采集异常和重跑分别保存。

## 本地分支审查

在本机原资产目录可用时运行 `& $py -B -X utf8 "$e/prepush_audit.py"`，再用 `git status -sb` 核对工作区。脚本只读已提交对象，逐个检查 origin/main..HEAD 各次提交与各自共同祖先的差异，包含后来删除的文件。它不修改历史，不推送。缺原始对照日志时停止，不给出通过结论。

旧自检日志含本机用户目录，按含上下文的补丁行计为 193 行，按新增和移除的目录出现次数计分别是 100 和 100（含短目录）。当前快照要求为零。按文件版本及按全部快照累计是另外两种统计，不能相加。旧提交仍含路径，外发前需负责人知情决定。

[第一次全文匹配](selfcheck/20261216_010751_close4_inventory.txt)命中 9 项，集中在录制前已有的脚本、生成器及朗读单。逐行核对了 dbb4326 和 9d2cefe 的文本。后来的朗读单只调整了背景声录制要求。对照只扣除同路径、同内容、相同次数的预设行，新增、重复或改写行继续扫描。密钥、转写字段和路径检查始终检查全文。[复测](selfcheck/20261216_010909_close4_recheck.txt)保留全部 37 个长度至少为 4 的非脚本对照串，未输出真人转写。短语、同文脚本、二进制图像内容仍需人工甄别。
