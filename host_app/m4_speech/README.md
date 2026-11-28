# M4 流式语音与双对象音频

负责人 **李昊睿**。维护 Windows VAD 门控、FunASR、流式 TTS、指挥官麦克风及按目标绑定的模拟被困人员音频。两类输入复用推理会话，通过 `source_role` 与 `session_id` 隔离。

- 订阅 M5/M6 的 `/hri/tts_text` 和 M6 的 `/hri/victim_audio_req`。
- 发布 `/hri/asr_text` 给 M5 和 M6。中间结果只供 GUI 显示，被困人员结果只供 M5 更新台账。

独立单测用本地麦克风或预录样本检查 VAD、流式字幕、最终句和超时。用契约中的播报与询问消息测试插话、清空队列、角色和目标 ID 绑定。

[接口契约 §3.2、§4.3–4.5](../../interfaces/CONTRACT.md)
