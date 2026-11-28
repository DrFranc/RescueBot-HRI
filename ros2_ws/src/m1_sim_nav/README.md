# M1 仿真与导航

负责人 **冯维翰**。维护废墟 Gazebo 场景、2D LiDAR 与 RGB-D、SLAM Toolbox 地图、Nav2 航点导航和 rosbag2 测试数据。导出地图后用实测坐标更新 [zones.json](../../../interfaces/zones.json)。

- 发布或由 Gazebo 提供 `/clock`、`/tf`、`/tf_static`、`/scan`、`/odom`、`/map`、`/robot_pose`、`/camera/image_raw`、`/camera/depth/image_raw`、`/camera/camera_info` 和 Nav2 的 `/cmd_vel_nav`。
- 依赖 Gazebo 时钟、传感器与 TF。Gazebo 底盘只接收 M6 的 `/cmd_vel_safe`。M1 提供 `/navigate_to_pose` Action 服务端，M6 为客户端。

独立单测在 WSL2 启动 Gazebo 和 SLAM/Nav2，核对 TF 链、RGB-D 对齐、初始地图、导航目标和取消响应。用测试客户端向 Nav2 发目标，检查 `/cmd_vel_nav`，并验证底盘入口重映射。

[接口契约 §2–3](../../../interfaces/CONTRACT.md)
