# 给 Claude Code 的只读复核提示词

请用中文独立复核《智能交互机器人技术与应用》第 16 组 RescueBot-HRI 的 M4 语音模块，负责人李昊睿。在本机仓库根目录工作。只读，不修改文件，不运行会写日志的测试，不播放或录制音频，不联网，不上传，不推送，不发 PR。不要在输出中复述真人录音或写入隐私。当前日期按韩国标准时间理解。

先读 AGENTS.md、COLLABORATION.md、interfaces/CONTRACT.md、host_app/m4_speech/README.md，再读同目录 RUNNING.md，以及 experiments/m4_speech 下的 EVIDENCE.md、TIMELINE.md 和 README.md。用 git status、git log 和 git diff --name-only origin/main...HEAD 核对提交和边界。只允许 host_app/m4_speech 与 experiments/m4_speech 两个目录。原始记录在本地 C:\rescuebot_assets 下的 m4_logs、m4_experiments、m4_raw、m4_recordings 和 m4_live。以现有文件为准，不采信未经核算的结论。

按以下顺序审查。

1. 检查询问、回应、取消后声卡尚未关闭、尾部 300 ms、普通播报时按 F8 的数据流。结合 test_isolation.py 和修前修后输出，找出任何跨角色泄漏、旧请求抢占或重复最终句风险。
2. 区分文件输入拒绝、有限窗口等待结束、连续流关键字命中和真实主力机急停。核对 estop_stream、estop_continuous 和日志。评估 3 dB 信噪门限、50 ms 背景下限、11000 ms 预算和 10500 ms 验收线是否原样保留。
3. 读 rescore_a.py 与原始 480 行，重算原声按句、按 136 字的 CER 和放行且动作正确率。检查原声去重、模拟风噪下限值、整段与人声段 SNR、M5 离线动作和 M6 的五条急停说法。区分子集与合并统计。
4. 读 B_actions_v2.csv 和 B_continuous.csv，核对删失、误切、跨句合并及后续动作，特别是 B08、B10、B13、B18、B19、B20。核查两次切片实际保留的尾部长度。不要把删失理解为成功。
5. 对照 C 两版顺序、开流时间与配对中位数，核对 R1 首次超线、重录后 20 次及最新 10 次。检查是否把本地计时或模拟台账写成主力机实测。
6. 检查 rehearse_live.ps1、live_capture.py、summarize_live.py 与 m4_live 三轮静默输出。检查丢包、重连、时钟差、会话 ID 复用和真实 GUI 入账的证据边界。确认主力机两条命令能否按 RUNNING.md 操作。
7. 核对 selfcheck 中最新 final、premerge、prepush_audit，检查输出中有无音频、转写、私密路径或密钥。不要输出任何敏感原文。

最后给出“能否进入主力机彩排”的结论。按阻塞、影响结论、可选改进分级，每项附文件行号、证据、影响和最小修复建议。区分已复现、代码推断和待实测。若没有阻塞项，直接说明。不要代写个人报告，不要求追加无关开发。
