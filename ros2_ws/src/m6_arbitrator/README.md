# M6 仲裁器、安全互锁与 rosbridge

负责人 **谷青原**。负责 WSL2 上的 7 态状态机、`L0 > L1 > L2 > L3` 安全互锁和本机 rosbridge 接入。

- 依赖 `/clock`、`/tf`、`/tf_static`、`/scan`、`/odom`、`/map`、`/robot_pose` 和 `/cmd_vel_nav`。作为 `/navigate_to_pose` 客户端发目标及取消请求。
- 订阅 `/hazard/detections`、`/hri/gesture_event`、`/hri/asr_text`、`/hri/task_cmd`、`/hri/gui_cmd` 和 `/system/heartbeat`。
- 唯一发布 `/cmd_vel_safe`、`/system/state`、`/system/metrics` 和 `/hri/victim_audio_req`。与 M5 分别按职责发布 `/hri/tts_text`。

独立单测注入契约事件、模拟雷达/里程计和 Nav2 响应。检查互锁优先级、急停后取消并持续输出零速度、心跳超时、安全条件满足时 GUI 显式复位，以及确认目标且停稳后进入 `INTERACTING`。

[接口契约 §3–5](../../../interfaces/CONTRACT.md)
