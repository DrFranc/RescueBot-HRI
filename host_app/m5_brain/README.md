# M5 任务大脑与双对象会话

负责人 **刘芷仪**。在 Windows 对接云 LLM Tool Calling、民用应急 SOP RAG，维护指挥官与模拟被困人员会话及目标台账。

- 订阅 `/hri/asr_text`、`/hazard/detections`、`/system/state`、`/map` 和 `/robot_pose`。与 M1、M6 共享 [zones.json](../../interfaces/zones.json)。
- 对指挥官任务做 Schema 与业务/地图边界双层校验，再向 M6 发布 `/hri/task_cmd`。向 M4 发布 `/hri/tts_text`。被困人员回应仅更新台账。

独立单测用契约样例及固定 LLM 响应测试区域别名、地图越界、无效工具参数、SOP 引用和角色隔离。验证中间字幕不会触发工具调用，被困人员文本不会触发运动。

[接口契约 §3、§4.3–4.6、§6](../../interfaces/CONTRACT.md)
