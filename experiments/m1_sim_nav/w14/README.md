# M1 W14 实测记录（2026-12-01）

测试环境为 WSL2 Ubuntu 22.04、ROS 2 Humble、Gazebo Classic 11 和 ROS 域 41。Gazebo 服务端运行，GUI 未开启。相同渲染环境变量下，`glxinfo -B` 返回 D3D12 AMD Radeon 860M。记录的 RTF 对应该环境和本轮 M1 负载。[渲染设备输出](renderer.txt)

## 构建和正式默认 Launch

`/cmd_vel_safe` 有 0 个发布端和 1 个订阅端（`ruins_diff_drive`）。`/cmd_vel_nav` 有 5 个发布端（Controller 与 Behavior Server）和 0 个订阅端。`/cmd_vel` 在图中不存在。Controller 与 BT Navigator 直接订阅 BestEffort `/odom`。正式默认节点图没有 relay，`/navigate_to_pose` 有 1 个 Action Server。

记录员在 16 秒墙钟窗口测得 `/robot_pose`、RGB、Depth、CameraInfo 的时间戳频率分别为 9.992、8.475、6.857、9.812 Hz，接收频率分别为 6.684、5.635、4.561、6.545 Hz。三路相机消息使用 `camera_optical_frame`。记录员收到完整 `map → odom → base_footprint → base_link` 链和传感器静态变换。另一段 20 秒原生 `gz stats` 窗口得到 99 个采样点，RTF 最小 0.98、均值 0.983、最大 0.99。

驶向 A 区的运动采样中，原生 RTF 均值 0.885、最低 0.22，88 个有效样本中有 13 个低于 0.7。连续下降出现在仿真时间约 104.1 s、地图位置约 `(3.12, 1.17) m` 之后，随后仿真步进恢复。该次运动窗口未达到全程稳定 ≥ 0.7。用干净构建重复固定补扫动作，40 秒的 196 个样本范围为 0.95–1.02、均值 0.975，短时下降未在这段不同轨迹的复测重现。[补扫动作复测 RTF](gz_stats_motion_repeat.csv) · [补扫实测位置](rtf_repeat_motion.txt) · [同时段 WSL vmstat](rtf_repeat_vmstat.txt)

- [colcon 输出](build.txt)
- [ROS 话题端点、Action、节点与时钟参数](default_graph.txt)
- [实时 TF、话题帧率、frame_id 和相机数据检查](live_stream.json)
- [Gazebo 原生 RTF 采样](gz_stats.csv)
- [独立导航运动时的 Gazebo 原生 RTF 采样](gz_stats_nav.csv)

## M2 RGB-D 样本

交付目录为 WSL `/mnt/c/rescuebot_assets/bags/m1_ruins_sample/` 和 Windows `C:\rescuebot_assets\bags\m1_ruins_sample\`。SQLite 包 730.2 MiB，跨度 46.780 仿真秒，共 12,502 条消息，10 个指定话题均有数据。[录制输出](bag_record.txt) · [ros2 bag info](bag_info.txt) · [SHA-256](bag_sha256.txt)

独立回放时 Gazebo 已退出。离线读库找到 278 组 RGB、Depth 和 CameraInfo 完全同时间戳的消息。回放检查订阅端收到 172 组，其中 166 组在检查窗口内查到了对应图像时间戳的 `map ← camera_optical_frame`。回放样本中 257 张 RGB 均非全黑且有空间变化，深度有效像素比例中位数 73.55%。V01、V02、H01、H02 均取得有效中心深度，分别为 2.490、2.519、2.407、2.269 m（中位数）。[回放输出](bag_replay.txt) · [存盘时间戳与位姿统计](bag_stamps.txt)

录制和回放使用 WSL 原生磁盘。一次直接写 Windows 挂载盘的试录报告缓存丢弃，随后以原生磁盘重新采集。正式交付文件与已回放的文件通过 SHA-256 校验。相机端点使用 BestEffort，订阅端实际同帧配对数受传输和处理节奏影响。

## M5/M6 区域候选

全局规划参数 `allow_unknown: false`。先用带本地碰撞检查的转向、短距直行补扫真实栅格，再通过 `/navigate_to_pose` 检查 `home → A → B → C → home`。验收脚本匹配 Nav2 的 0.16 m 和 0.20 rad 目标容差。取消试验等到实际里程计和导航线速度均表明机器人在前进，再记录请求发出到第一条全零 `Twist` 的单调时钟延迟，以及随后 1 秒内的非零指令数。[导航逐点与取消原始输出](nav_check.txt) · [位姿轨迹](nav_trace.csv) · [独立 relay 的端点](local_relay.txt)

最终配置五次到达均返回 `SUCCEEDED`，XY 误差为 0.1371–0.1468 m。B 区航行中，经过 `y=1.80–3.15 m` 区段的 44 个样本在 `x=2.472–2.522 m`。取消前导航线速度为 0.35 m/s，取消请求到第一条零指令为 48.98 ms，随后 1 秒内非零指令数为 0，Action 返回 `CANCELED`。

候选配置通过现有 `interfaces/validate_contract.py::validate_zones`。边界来自实测 `/map` 的栅格原点、尺寸与分辨率，四项目标在该图中均落在自由格。[候选 JSON](../../../ros2_ws/src/m1_sim_nav/config/zones_verified.json) · [实测栅格](ruins_nav_map.pgm) · [地图元数据](ruins_nav_map.yaml) · [地图保存输出](map_save.txt)
