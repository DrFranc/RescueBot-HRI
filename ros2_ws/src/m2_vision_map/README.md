# M2 机载视觉与语义地图

负责人 **胡子云**。负责目标检测、RGB-D 像素反投影、TF2 到 `map` 的变换、多帧去重及语义标注。主闭环先用标志物/ArUco，倒地外观线索用独立素材测试。

- 依赖 `/camera/image_raw`、`/camera/depth/image_raw`、`/camera/camera_info`、`/tf`、`/tf_static`、`/clock`、`/map` 和 `/robot_pose`。
- 发布 `/hazard/detections` 给 M5 和 M6。深度无效、TF 缺失或置信度低时输出 `needs_review` 和 `map_xy=null`。

独立单测用已知内参与 TF 的 RGB-D 样本核对 `map` 坐标，再用 M1 的 rosbag2 回放验证时间对齐。注入无效深度、缺失 TF 和低置信度，检查待核查标注并用契约工具校验发布消息。

[接口契约 §3、§4.1](../../../interfaces/CONTRACT.md)
