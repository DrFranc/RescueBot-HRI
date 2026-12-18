# M1 废墟仿真、SLAM 与 Nav2 导航（个人任务书）

## W14 运行与交接

在 WSL2 的 Ubuntu 22.04 终端里执行下列命令。使用 ASCII 构建路径，方便 Gazebo 读取已安装的世界和材质。

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=41 ROS_LOCALHOST_ONLY=1
export GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
export RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets

cd /root/rescuebot_repo/ros2_ws
build_root="$HOME/m1-w14-build"
mkdir -p "$build_root"
colcon --log-base "$build_root/log" build --base-paths src/m1_sim_nav \
  --build-base "$build_root/build" --install-base "$build_root/install" \
  --packages-select m1_sim_nav
source "$build_root/install/setup.bash"
```

**正式联调**。启动 Nav2、SLAM Toolbox、Gazebo 和位姿发布。M6 负责向底盘发布 `/cmd_vel_safe`。要打开 Gazebo 窗口可加 `gui:=true`，要打开 RViz 可加 `rviz:=true`。

> **WSL2 时钟避坑（`EXP-002` 实测）**：若 WSL2 同时运行 `systemd-timesyncd` 且宿主机时间与 NTP 存在秒级偏差，每 32 s 的 `CLOCK_REALTIME` 回拨会令 Gazebo 11 `World::Step()` 休眠停步并触发 M6 `node_fault`。联调机须提前在 WSL2 执行 `systemctl mask --now systemd-timesyncd`（由宿主机统一同步时钟）。

```bash
ros2 launch m1_sim_nav ruins.launch.py
```

**仅 M1 独立导航自测**。先退出正式仿真及 M6，再显式开启临时速度转发。在另一终端加载相同环境后运行验收命令，给候选和轨迹指定新的输出路径。脚本先沿固定观测路线补扫，使用 Nav2 的本地碰撞检查执行短距转向和直行，再回到 home 开始 `NavigateToPose` 逐点验收。在线 SLAM 正式联调启用 `allow_unknown: true`，允许全局规划器穿过未知区生成初路径并在实时激光建图遇到障碍时动态重规划（全程由局部代价地图与 M6 L1 防撞兜底）。

```bash
ros2 launch m1_sim_nav ruins.launch.py enable_local_relay:=true
# 另一终端，加载相同环境后执行
cd /root/rescuebot_repo
verify_dir="$(mktemp -d)"
python3 experiments/m1_sim_nav/nav_check.py \
  --candidate "$verify_dir/zones_verified.json" --trace "$verify_dir/nav_trace.csv"
```

`/scan` 和契约的 `/odom` 使用 BestEffort。Humble Nav2 的里程计读者使用系统默认 QoS，Controller 和 BT Navigator 通过按话题加载的 Fast DDS 配置直接以 BestEffort 订阅 `/odom`。差速插件使用编码器里程计，SLAM Toolbox 估算 `map → odom`。Nav2 Controller 和 Behavior Server 的速度都在 `/cmd_vel_nav`，Controller 在取消控制目标时发布零速度。[Gazebo ROS 差速插件](https://github.com/ros-simulation/gazebo_ros_pkgs/blob/ros2/gazebo_plugins/src/gazebo_ros_diff_drive.cpp) · [Nav2 Humble Controller](https://api.nav2.org/nav2-humble/html/controller__server_8cpp_source.html) · [Humble Fast DDS 按话题配置](https://github.com/ros2/rmw_fastrtps/tree/humble#applying-different-profiles-to-different-entities)

**M2 录包与回放**。录包流程使用仅仿真启动，确保 M6、Nav2 和本地速度转发均已退出。采集脚本核对底盘订阅者后执行 45 秒仿真时间的局部巡回，在 WSL 原生磁盘写入 SQLite，再复制到交付路径。录包命令拒绝覆盖已有路径。回放前先停止采集用 Gazebo。如果数据包在 `/mnt/c`，验证脚本先顺序复制到 WSL 临时目录，再执行 `ros2 bag play --clock`，避免共享盘随机读取拖慢回放。验证还会核对原始 `/clock` 的录包计数，回放时只使用播放器生成的时钟。

```bash
ros2 launch m1_sim_nav ruins.launch.py enable_nav:=false
# 另一终端，加载相同环境后执行
cd /root/rescuebot_repo
bash experiments/m1_sim_nav/record_sample.sh
# 停止仿真后
bash experiments/m1_sim_nav/verify_sample.sh
```

### ArUco 标志板真值

字典为 OpenCV `DICT_4X4_50`。坐标是 Gazebo `world` 中标志面中心（单位 m），朝向指板面朝外的法向。黑色编码方形边长约 0.341 m，含白边的纹理面边长为 0.54 m。相机 RGB、Depth 和内参共用 `camera_optical_frame`。用图像时间戳查 `map ← camera_optical_frame`，将反投影结果落在 SLAM 地图中。真值表始终以 Gazebo 世界系为准，SLAM 优化后的地图坐标可能出现小幅漂移。

| 标志 | ID | world x | world y | world z | 板面朝向 |
|---|---:|---:|---:|---:|---|
| V01 | 1 | 2.60 | 0.45 | 0.34 | −X |
| V02 | 2 | −0.90 | 2.40 | 0.34 | −Y |
| H01 | 10 | −2.60 | −0.25 | 0.34 | +X |
| H02 | 11 | 0.60 | −2.45 | 0.34 | +Y |

场景 B 的北侧两道隔墙内缘相距 0.94 m。可用 `python3 scripts/generate_ruins.py` 重新生成废墟世界和 PNG 纹理。

阶段 1 的构建、速度隔离、传感器、RTF、录包和导航原始输出见 [W14 实测记录](../../../experiments/m1_sim_nav/w14/README.md)。供 M5/M6 审核的候选位于 [config/zones_verified.json](config/zones_verified.json)。

---

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 1 冯维翰（组长）
- **Git 分支**：`feat/m1-sim-nav`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `ros2_ws/src/m1_sim_nav/` 及个人实验目录 `experiments/m1_sim_nav/`；更新实测坐标后的 [interfaces/zones.json](../../../interfaces/zones.json) 需经 PR 通知 M5、M6。
- **运行环境**：WSL2 Ubuntu 22.04 + ROS 2 Humble + Gazebo 11（全节点强制 `use_sim_time:=true`）。启动前必须声明：
  ```bash
  source /opt/ros/humble/setup.bash
  export ROS_DOMAIN_ID=41
  export ROS_LOCALHOST_ONLY=1
  export GALLIUM_DRIVER=d3d12
  export MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
  ```

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../../AGENTS.md) ｜ [COLLABORATION.md](../../../COLLABORATION.md) ｜ [DECISIONS.md](../../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../../interfaces/CONTRACT.md) §2、§3.1、§6 ｜ 共享区域文件：[interfaces/zones.json](../../../interfaces/zones.json)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §2.4、§2.11、§2.12。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/03）
1. **Gazebo 废墟世界与差速 RGB-D 机器人**：
   - 构建地面可通行、含墙体/散落障碍/窄通道及 ArUco/语义标志物与模拟人员模型的废墟世界。
   - 机器人搭载 2D LiDAR、里程计、IMU 与同步 RGB-D 相机，确保 TF2 链 `map -> odom -> base_link -> {base_scan, camera_link, camera_optical_frame}` 完整有效。
   - 若 Gazebo 默认相机话题名不同，必须在 launch 中统一重映射（remap）到 `/camera/image_raw`、`/camera/depth/image_raw`、`/camera/camera_info`。
2. **SLAM Toolbox + Nav2 与底盘安全隔离**：
   - 启动 SLAM Toolbox 实时建图，发布 `/map` 与 10 Hz `/robot_pose`（`geometry_msgs/msg/PoseStamped`，`map -> base_link`）。
   - **安全铁律**：将 Nav2 速度输出重映射至 `/cmd_vel_nav`；Gazebo 差速底盘**仅允许订阅 `/cmd_vel_safe`**（由 M6 独占发布，联调前本地自测可用临时 relay，不得合入正式 launch）。
   - 开放 `/navigate_to_pose` Action Server，确保收到 Goal Cancel 时能立即停止输出 `/cmd_vel_nav`。
3. **DoD 自检**：
   - Gazebo 原生 RTF 稳定 ≥ 0.7（参考 `EXP-001` 基线 `0.96–1.00`）；
   - 通过 CLI 发送 `NavigateToPose` 目标与 Cancel，验证机器人避障到达与取消响应。

## 4. 关键阻塞点与上下游交接协议
- **你是全组上游底座，几乎不被他人阻塞，须优先产出两份破阻交付物**：
  1. **12/01（周二晚前）交付 `rosbag2` 给 M2 胡子云**：手动控制仿真车绕标志物行驶 30–60 s，执行 `ros2 bag record`（必含 `/clock`、`/tf`、`/tf_static`、`/scan`、`/odom`、`/map`、`/robot_pose`、`/camera/image_raw`、`/camera/depth/image_raw`、`/camera/camera_info`）。**交付前必须执行 `ros2 bag info` 与 `ros2 bag play` 回放核验**：确认 `/clock`、`/tf_static` 与 RGB-D 话题时间戳同步且消息数非空，可支撑 M2 像素反投影；随后压缩传群文件/网盘并提醒 M2 放到 `C:\rescuebot_assets\bags\`（WSL2 侧 `/mnt/c/rescuebot_assets/bags/`）。
  2. **12/02（周三晚前）交付实测 `interfaces/zones.json` 给 M5 & M6**：导出废墟地图真实 `bounds_xy`、`home`、`zone_A/B/C` 世界坐标替换占位值，**在真实 `/map` 上经 Nav2 实地核验 `home` 与各区航点可达**，跑通 `python -X utf8 interfaces/validate_contract.py --self-test` 后发起 PR；因涉及 `interfaces/` 目录，须按 `AGENTS.md` 规则**经 M1 与 M6 共同审定合并**，随后在群里 `@刘芷仪 @谷青原`。

## 5. Gate 1 / Gate 2 联调接入指南
- **Gate 1（12/04 周五首棒）：`M1 + M6`**：在主力机启动废墟仿真 + Nav2（底盘监听 `/cmd_vel_safe`），与谷青原联调 `/cmd_vel_safe` 接管、L1 近距截断与 L0 急停 Cancel；随后依次接入 `+M3`、`+M5`，**验证场景 A 的建图与导航部分（语义标注待 Gate 2 M2）以及场景 B、E**。
- **Gate 2（12/07 – 12/09）**：保持底座稳定并配合接入 `+M2`、`+M4`，跑通完整场景 A–E，协助监控宿主机 RAM 持续 ≤ 92% 与 Gazebo 原生 RTF ≥ 0.7。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 对照报告 §2.11 与 §2.12 节目标（基础导航成功率 ≥ 90%；若启用进阶前沿探索，可达区域覆盖率 **≥ 80%**），在 `experiments/m1_sim_nav/` 开展并保存实测 CSV/JSON 与图表：
  - **实验对照条件**：不同障碍密度与代价地图膨胀半径（inflation_radius）对比；固定航点巡检 vs. 前沿探索（若启用进阶项）。
  - **量化指标**：导航成功率、路径长度、覆盖率，以及基于仿真真值（如模块内离线 `/ground_truth` 话题，**非跨模块契约接口，仅作 M1 离线评测输入**）计算的 `evo` 轨迹误差（ATE / RPE）。
  - **红线重申**：仿真真值**严禁输入 SLAM 或导航算法**；所有指标必须来自真实仿真运行日志。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：2D SLAM 建图、指定区域/航点巡检导航、动态避障、一键返航、`rosbag2` 与实测 `zones.json` 交付。
- **进阶止损（ADR-001）**：前沿自主探索（Frontier Exploration）与复杂动态障碍仅作进阶项；若 W14 出现导航频繁卡死，立刻锁死航点/区域巡检保底。
