# M3 指挥官手势

负责人 **郭佳祺**。在 Windows 用 `640×480` 摄像头和 MediaPipe 识别五类静态手势及无手势，维护 `IDLE → CANDIDATE → ACTIVE` 三态迟滞与张掌急停短确认路径。

- 离散发布 `/hri/gesture_event` 给 M6，进入 `ACTIVE` 或急停短确认时发一次。M6 负责识别结果到控制动作的绑定。
- 依赖本地摄像头、ASCII 路径中的模型。联调通过 rosbridge 收发，`/system/state` 可用于查看共享系统状态。

独立单测用录制样本检查六类识别结果，用时间戳序列验证抖动过滤、只上报一次与张掌短确认，再校验生成事件。

[接口契约 §3.2、§4.2](../../interfaces/CONTRACT.md)
