# M6 指挥 GUI 与遥测看板

负责人 **谷青原**。在 Windows 实现四宫格指挥 GUI，显示相机、语义地图与位姿、交互和系统遥测。M6 也负责宿主机桥接心跳侧的联调。

- 依赖经 rosbridge 读取的 `/camera/image_raw`、`/map`、`/robot_pose`、`/hazard/detections`、`/hri/asr_text`、`/system/state` 和 `/system/metrics`。从 `/hri/task_cmd` 的 `reply_text` 读取任务回复。
- 人工操作经 `/hri/gui_cmd` 发往 M6 仲裁器。急停复位需人工显式确认，能否复位由仲裁器判定。
- `/system/heartbeat` 由宿主机桥接守护进程以 5 Hz 发布给仲裁器。

独立单测用契约样例和合成相机/地图消息验证显示。用隔离的桥接客户端检查按钮输出、人工复位确认与断连时的状态反馈。

[接口契约 §3、§4.7–4.10、§5](../../interfaces/CONTRACT.md)
