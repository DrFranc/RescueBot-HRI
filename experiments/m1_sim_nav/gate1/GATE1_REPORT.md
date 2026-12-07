# RescueBot-HRI Gate 1 无头联调报告

## 1. 环境与执行摘要

执行日期为 2026-12-07（北京时间）。

[已核实] **Gate 1 未过闸。** Step 0 通过。Step 1 已复核 M1/M6 速度话题、Windows 真实桥接和首个补扫航点。前往第二个补扫航点时，仿真传感消息停更并触发 M6 的 `node_fault`，Nav2 随即取消目标。本轮停在场景 A，未进入后续场景与模块。

| 项目 | 实测或核验结果 |
|---|---|
| 仓库 | Windows `HEAD`、本地 `main` 与 WSL `HEAD` 均为 `cb98c238ac70a9e71af28f085c77074ce4ee5c96`。Windows checkout 为 `C:\Users\Weihan\Desktop\BUPT\大三上\005 智能交互机器人技术与应用\小组项目`，WSL 通过 `/root/rescuebot_repo` 进入同一 checkout。 |
| Windows | Windows 11 构建号 `10.0.26300.0`，PowerShell `7.7.0`，Python `3.12.10`。隔离环境 `C:\rescuebot_envs\gate1_host` 安装 `websockets 17.4`、`pillow 13.0.0`。 |
| WSL2 与渲染 | `Ubuntu-22.04`，Ubuntu 22.04.5 LTS，内核 `6.18.33.2-microsoft-standard-WSL2`，ROS 2 Humble，Gazebo 11.10.2，rosbridge-server `2.0.8`。按启动要求声明 D3D12 变量，`glxinfo -B` 实测 WSL OpenGL 上下文为 `D3D12 (NVIDIA GeForce RTX 5060 Laptop GPU)`。 |
| 构建与启动 | M1 构建于 `/root/m1-w14-build`，M6 独立构建于 `/root/m6-gate1-build`。另实跑原版 `run_m6_wsl.sh`，脚本完成默认构建、启动 M6 和 rosbridge，Windows 连接成功。 |
| Gazebo 原生 RTF | 首轮底座 `gz stats -p` 在仿真时间 ≥ 2 s 的未暂停样本中，最小 / 中位 / 最大为 **0.99 / 1.00 / 1.00**（56 样本）。场景 A 故障轮为 **0.98 / 1.00 / 1.00**（121 样本），原生采样流最后一行停在仿真时间 **26.121 s**。 |
| M6 `gazebo_rtf` | 底座非空样本 11 个，范围 **0.980–1.000**。故障轮 23 个，范围 **0.388–1.011**，中位数 **0.997**。末次 **0.388** 低于 **0.7**，原生 RTF 表只统计收到的样本。 |
| 宿主机 RAM | Windows `GlobalMemoryStatusEx` 每秒采样系统物理内存，已用 = 总量减可用量。全轮日志峰值 **21.24 / 31.12 GiB，约 68%**，见 `-scene-a/host-memory.jsonl:16`。故障轮峰值 **20.81 GiB，约 66%**，见 `-core-scenes-live/host-memory.jsonl:10`。 |

**执行命令。** 从上述 Windows 仓库根目录调用。下列 `*-repro` 为新增输出目录名，实际轮次见后表。Windows 调用 WSL 使用正常会话，早期默认沙箱调用返回 `Wsl/E_ACCESSDENIED`。NAT 模式的 localhost HTTP 代理警告留在日志中，实测 TCP 与 WebSocket 回环可用。

```powershell
$g = 'experiments/m1_sim_nav/gate1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -X utf8 interfaces/validate_contract.py --self-test
wsl.exe --list --verbose
python -X utf8 -m venv C:/rescuebot_envs/gate1_host
$py = 'C:/rescuebot_envs/gate1_host/Scripts/python.exe'
& $py -X utf8 -m pip install --no-input --retries 1 --timeout 15 --index-url https://pypi.org/simple -r host_app/m6_gui/requirements.txt
python -X utf8 "$g/invoke_wsl.py" "$g/wsl-inspect-repro.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/inspect_wsl.sh
python -X utf8 "$g/invoke_wsl.py" "$g/m1-build-repro.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/build_wsl.sh m1_sim_nav
python -X utf8 "$g/invoke_wsl.py" "$g/m6-build-repro.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/build_wsl.sh m6_arbitrator
& $py -X utf8 "$g/check_host.py" "$g/base-repro"
& $py -X utf8 "$g/scene_a.py" "$g/scene-a-repro" direct-m6
& $py -X utf8 "$g/scene_safety.py" "$g/core-scenes-repro"
python -X utf8 "$g/summarize.py" "$g/base-repro" "$g/scene-a-repro" "$g/core-scenes-repro"
git status -s
```

`build_wsl.sh` 在 `/root/rescuebot_repo/ros2_ws` 加载 `/opt/ros/humble/setup.bash` 后执行以下构建。每轮由 `launch_stack.sh` 首先启动 M1，等到真实 `/scan`、`/odom`、`/robot_pose` 和 Nav2 Action Ready，再启动 M6。正式 M1 启动使用默认关闭的本地 relay。启动组通过脚本处理退出信号。

```bash
export ROS_DOMAIN_ID=41 ROS_LOCALHOST_ONLY=1
export GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
export RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets
source /opt/ros/humble/setup.bash
cd /root/rescuebot_repo/ros2_ws
colcon --log-base "$HOME/m1-w14-build/log" build --base-paths src/m1_sim_nav --build-base "$HOME/m1-w14-build/build" --install-base "$HOME/m1-w14-build/install" --packages-select m1_sim_nav --event-handlers console_direct+
colcon --log-base "$HOME/m6-gate1-build/log" build --base-paths src/m6_arbitrator --build-base "$HOME/m6-gate1-build/build" --install-base "$HOME/m6-gate1-build/install" --packages-select m6_arbitrator --event-handlers console_direct+
source "$HOME/m1-w14-build/install/setup.bash"
source "$HOME/m6-gate1-build/install/setup.bash"
ros2 launch m1_sim_nav ruins.launch.py
# 另一个进程，待 M1 就绪
ros2 launch m6_arbitrator m6_arbitrator.launch.py use_sim_time:=true zones_path:=/root/rescuebot_repo/interfaces/zones.json
# direct-m6 轮次在 M6 步骤直接使用下列原版入口
/root/rescuebot_repo/ros2_ws/src/m6_arbitrator/scripts/run_m6_wsl.sh
# 运行期间采证
ros2 topic info /cmd_vel_safe --verbose --no-daemon --spin-time 1
ros2 topic info /cmd_vel_nav --verbose --no-daemon --spin-time 1
gz stats -p
```

**原始日志索引。** 以下路径相对于本报告目录。每轮里的 `host-bridge.jsonl` 记录 Windows 单调时间和收发消息，地图记录保留栅格元数据、本轮检查的单元值及其仿真时间戳，`host-memory.jsonl` 记录 RAM 采样。`m1-launch.log`、`m6-launch.log`、`ros-log/` 是各节点和 launch 原始输出。`gazebo-native.csv`、`m1-ready.log`、`topology-*.log`、`listener-wsl.log`、`stack-supervisor.raw`、`stack-supervisor.log`、`cleanup-wsl.log` 按各轮实际推进位置生成。表中 `R` 为目录前缀 `run-20261207-190659-269`。

| 路径 | 内容 |
|---|---|
| [R/](./run-20261207-190659-269/) | `step0-contract.log`、`step0-windows-inspect.log`、`step0-host-python.log`、`step0-wsl-preflight.log`、`step0-wsl-inspect.log`、`step0-wsl-repo-and-stack.log`、两份 `step0-build-*.log`、重试终端日志、`all-run-samples-summary.log`、Git 前后记录与最终清理记录。早期 WSL preflight 混入原生 UTF-16LE 诊断，后续用 `invoke_wsl.py` 单独采集可读 UTF-8 输出。 |
| [R-step1/](./run-20261207-190659-269-step1/) | 正式 launch 的首轮真实底座、ROS 图、12 s Windows 心跳和遥测。 |
| [R-scene-a/](./run-20261207-190659-269-scene-a/) · [R-scene-a-retry/](./run-20261207-190659-269-scene-a-retry/) | 场景 A 首跑与快速连接重试，两次均在启动期进入 `heartbeat_timeout`。重试轮还采集了原始 `/scan`。 |
| [R-scene-a-recover/](./run-20261207-190659-269-scene-a-recover/) · [R-scene-a-live/](./run-20261207-190659-269-scene-a-live/) | 直接验证 M6 原版启动脚本。首轮诊断脚本在 ROS 图发现时退出，改为重查后复跑。后一轮到达首个补扫点，第二点仍为未知栅格。 |
| [R-core-scenes/](./run-20261207-190659-269-core-scenes/) · [R-core-scenes-live/](./run-20261207-190659-269-core-scenes-live/) | 首轮启动复位用到历史安全样本，M6 保持锁定。修复诊断脚本的样本选择后，最终故障轮到达首点，并在前往第二点过程中触发 `node_fault`。 |

## 2. Gate 1 逐项验收结果表

| 步骤 / 场景 | 结果 | 核心实测与证据 |
|---|---|---|
| Step 0 · 契约自检 | PASS | 自检通过 12 个示例、10 个 Topic 和磁盘 `zones.json`。 `R/step0-contract.log:13`。 |
| Step 0 · Commit、编译、宿主机依赖 | PASS | Windows `main` 与 WSL `HEAD` 一致，两个 colcon 构建退出 0，隔离环境可导入 `websockets`，且连接 API 支持 `proxy` 与 `compression`。 `R/step0-windows-inspect.log:6`、`R/step0-wsl-repo-and-stack.log:5`、`R/step0-build-m1_sim_nav.log:56`、`R/step0-build-m6_arbitrator.log:59`、`R/step0-host-python.log`。 |
| Step 1 · M1 → M6 启动、ROS 图、真实 Windows 桥接 | PASS | `/cmd_vel_safe` 只有 M6 发布，由 Gazebo 差速插件订阅。在故障轮图快照中，`/cmd_vel_nav` 有 5 个 Nav2 发布端（Controller 和 Behavior Server），M6 已订阅，诊断桥仅额外订阅。Windows 使用 `proxy=None, compression=None` 连通 `127.0.0.1:9090`。 `R-step1/host-bridge.jsonl:9`、`R-core-scenes-live/topology-cmd_vel_safe.log:5`、`R-core-scenes-live/topology-cmd_vel_nav.log:5`、同文件 :93。 |
| Step 1 · 原版 M6 启动脚本 | PASS | 直接执行可完成默认构建，并带真实桥接和 M6 节点启动。 `R-scene-a-live/m6-launch.log:1` 至 :25。 |
| Step 1 · 5 Hz 心跳和稳态遥测 | PASS | 首轮 12 s 内 60 条心跳，发送间隔中位数 203 ms、最大 219 ms，无 `node_fault`。状态及指标均有回包。启动竞争见 P1-02。 `R-step1/host-bridge.jsonl:13` 至 :153，`R/all-run-samples-summary.log:1` 起。 |
| Step 1 · RTF 连续性 | FAIL | 稳态 RTF 达标，场景 A 故障轮 M6 单次跌至 **0.388**，原生 `gz stats` 流停止。 `R-core-scenes-live/host-bridge.jsonl:2425`、`R-core-scenes-live/gazebo-native.csv:128`。 |
| Step 1 · A，现场地图与首次补扫 | PASS | `(0.55, 0.0)` 是已知自由区，收到了 `NAVIGATING → IDLE`、Nav2 `SUCCEEDED(4)`。故障轮 `map` 位姿从约 `(0, 0)` 到 `(0.404, 0.000)`，位置误差 **0.146 m**，指令至测得停稳状态 **1.765 s**。 `R-core-scenes-live/host-bridge.jsonl:420` 至 :423、:629。 |
| Step 1 · A，第二次补扫、`zone_A`、`return_home` | FAIL | 第二点 `(1.80, 1.10)` 此轮已成为自由栅格，规划初期多次无有效路径，恢复行为后 Controller 收到路径。随后 `NAVIGATING → ESTOP(node_fault)`、Nav2 `CANCELED(5)`。测试在补扫阶段中止，`zone_A` 导航与 `return_home` 未发出。 `R-core-scenes-live/host-bridge.jsonl:767` 至 :770、:2449 至 :2456；`m1-launch.log:210` 至 :256。 |
| Step 1 · B，窄道重规划或受控近障 L1 正向截断 | BLOCKED | 未进入受控场景。静止起点曾上报 L1 与近距回波，见 P1-03。 |
| Step 1 · E，运动中 GUI 急停、Cancel、零速与刹停耗时 | BLOCKED | 未发送测试 `gui_estop`。场景 A 意外触发的 `node_fault` 单独留证：Windows 收到锁定状态和同一采样刻度的零 `/cmd_vel_safe`，约 **31 ms** 后收到 Cancel 终态。故障时 `/odom` 已停更，刹停耗时未测。 `R-core-scenes-live/host-bridge.jsonl:2385`、:2449 至 :2454。 |
| Step 1 · E，锁定期间 3 项拒绝、确认复位、主动断心跳与恢复 | BLOCKED | 未进入场景 E 试验，拒绝率与显式复位闭环未实测。启动期自发 `heartbeat_timeout` 和一次复位拒绝见 P1-02 与 P2-02。 |
| Step 2 · C，M3 单测和回放、FSM 与桥接控制协议 | BLOCKED | Step 1 未过闸。未运行 M3 单测、回放或四类离散事件，未测 ESTOP、暂停、恢复或返航。 |
| Step 3 · M5 合法指令、越界拒单、E 语音冲突、中间句忽略 | BLOCKED | Step 1 未过闸。未启动 `--bridge`，未注入任何 ASR 测试报文。 |
| GUI、物理摄像头、场景 D、M2/M4 | NOT_RUN | 现场项及 Gate 2 安排见第 5 节。 |

## 3. 问题与跨模块 Bug 反馈单

### P0-01 · M1 主查、M6 协查：场景 A 补扫期间传感流停更，L0 取消导航

- **定位入口。** M1 `ros2_ws/src/m1_sim_nav/launch/ruins.launch.py:42` 至 :49 启动 Gazebo。 `models/ruins_waffle/model.sdf:55` 至 :68 涉及 `/scan`，:127 至 :139 涉及差速与里程计。M6 `ros2_ws/src/m6_arbitrator/m6_arbitrator/arbitrator_core.py:633` 至 :654 合并判断雷达、里程计与 Action Server 健康，触发 `node_fault`，`arbitrator_node.py:308` 至 :316 执行看门狗和 RTF 采样。
- **最小复现。** 从 Windows 仓库根目录执行 `& C:/rescuebot_envs/gate1_host/Scripts/python.exe -X utf8 experiments/m1_sim_nav/gate1/scene_safety.py experiments/m1_sim_nav/gate1/core-scenes-repro`。失败前只用桥接下发两条已知自由区 `navigate_to`（`[0.55, 0.0, 约 0]`，再 `[1.80, 1.10, 0.6691]`）。若第二点仍为未知栅格，诊断脚本只接受实时栅格下的补扫候选。本故障轮一次复现。
- **实际时间线。** 以 Windows 收到锁定状态的单调时间为零，最后一条 `/scan` 在 **−1,032 ms**（仿真时刻 26.234 s，`host-bridge.jsonl:2388`），最后一条 `/odom` 在 **−1,047 ms**（26.212 s，:2385）。`/cmd_vel_nav` 在 **−16 ms** 仍请求前向 **0.35 m/s**（:2447），最后一条已发心跳在 **−157 ms**（:2441）。:2449 报 `ESTOP/node_fault`，:2451 报全零安全速度，:2453 报该目标取消。:2425 的 `gazebo_rtf` 为 **0.388**。`m1-launch.log:252` 至 :256 有 `Failed to get result for follow_path in node halt` 和 `Client requested to cancel the goal`。
- **归因。** [已核实] Windows 同时失去三路仿真派生流 `/scan`、`/odom`、`/robot_pose`，可继续收到仲裁遥测及速度命令，Gazebo 原生采样也停止。[推论] 优先复查 Gazebo 更新与传感链路。现有 Windows 接收时间和 M6 汇总原因还不能定位 Gazebo 更新线程、ROS 发布端、DDS 到 M6 的具体故障点，也不能区分 M6 内部究竟哪个条件首先超时。建议责任人复现时在 WSL 同时采集原生 `/clock`、`/scan`、`/odom` 的单调到达间隔与 Action Server 就绪变化。没有足够证据提出 M1 最小修复 diff。

### P1-01 · M1：空图补扫路径有条件通过，单个自由栅格不足以说明可达

- **定位入口。** `ros2_ws/src/m1_sim_nav/README.md:27` 至 :37、`experiments/m1_sim_nav/nav_check.py:31` 至 :35 和 :132 至 :152、`ros2_ws/src/m1_sim_nav/config/nav2.yaml:112` 至 :120。M1 单模块说明采用独立 Spin / DriveOnHeading 补扫。正式 Gate 1 经 M6 的 GUI 协议，仍保留 Nav2 全局规划与 M6 速度互锁。
- **最小复现。** 用前一条场景 A 命令启动新建地图，采集 `/map`，导航到首个补扫点，检查第二点及通往该点的代价地图。
- **实际证据。** `R-scene-a-live/host-bridge.jsonl:363` 的首点成功，:460–:462 记录 `zone_A` 与第二点仍为 `-1`，该轮安全退出。最终轮第二点栅格为 0（`R-core-scenes-live/host-bridge.jsonl:769`），`m1-launch.log:211` 至 :245 仍反复报告 `GridBased failed to generate a valid path`。:246 至 :250 记录 Backup 完成并开始跟踪新路径。该现象需与随后发生的传感流停更分别定位。

### P1-02 · M6：并行拉起 rosbridge 和仲裁时，首跳 Windows 心跳存在启动竞争

- **定位入口。** `ros2_ws/src/m6_arbitrator/launch/m6_arbitrator.launch.py:17` 至 :41 并行起两个进程。`m6_arbitrator/arbitrator_core.py:618` 至 :632 在首条有效心跳前也按启动时间检查 1 s 窗口，:959 至 :969 检查显式复位与当前安全条件。
- **最小复现。** 执行第 1 节 `check_host.py` 命令数次，比较 `m6-launch.log` 启动、桥接 Client connected 与首个状态，确认后续 5 Hz 心跳已收到。
- **实际证据。** `R-scene-a/m6-launch.log:6` 和 :13 的 M6 启动至桥接客户端连接约 **0.998 s**，`host-bridge.jsonl:27` 首包已是 `heartbeat_timeout`。`R-scene-a-retry/m6-launch.log:6` 和 :13 约 **0.973 s**，`host-bridge.jsonl:51` 同样锁定。随后健康指标中 `host_bridge=true`，锁仍保持，符合锁定语义。首轮底座、直接启动后完成首次补扫的一轮及最终故障轮均有正常进入 IDLE 的证据。建议与 M6 确认可复现的正常启动编排。

### P1-03 · M1 主查、M6 协查：静止起点偶发前向近距回波

- **定位入口。** M1 `ros2_ws/src/m1_sim_nav/models/ruins_waffle/model.sdf:51` 至 :68，M6 `arbitrator_core.py:56` 至 :88、:377 至 :389 和 :668 至 :688。
- **最小复现。** 执行第 1 节 `scene_a.py` 命令，从连接到场景开动之前检查起点 `/scan`、`/odom` 和 `/system/state`。运行 `summarize.py` 可汇总原始四舍五入前的距离与射线角。
- **实际证据。** `R-scene-a-retry/host-bridge.jsonl:59`、:78、:83 的近距波束约 **0.123–0.136 m**，该轮 **89 帧中 12 帧**的前向最小有效距离小于 0.25 m，起点未发送任何运动指令。底座轮记录 **12 条 `IDLE/L1`** 状态。近距源头待查，原始扫描已包含这些数值。M6 依激光更新 L1 以及安全复位资格，该观察不能替代场景 B 的受控截断验证。

### P2-01 · M1 / M6：退出时出现 ROS 异常日志

- **定位入口。** `ros2_ws/src/m1_sim_nav/scripts/robot_pose_publisher:32` 至 :41 和 `ros2_ws/src/m6_arbitrator/m6_arbitrator/arbitrator_node.py:324` 至 :333。
- **最小复现。** 运行 `check_host.py`，等底座诊断结束自动停止，随后检查两份 launch 日志。
- **实际证据。** `R-step1/m1-launch.log:257` 至 :272 与 :289 记录 `ExternalShutdownException` 和退出码 1。`R-scene-a-retry/m6-launch.log:67` 记录仲裁进程关闭时退出码 1。部分轮次的即时清理快照记录过退出后的 Gazebo 僵尸项，最终复查无对应进程或监听。该项与行驶中的传感流故障分开记录。

### P2-02 · 本轮诊断程序：ROS 图查询与复位样本选择的早期缺陷

- **定位入口。** Gate 1 实验脚本 `launch_stack.sh` 的话题查询段、`scene_a.py:89` 至 :100 和 :191 至 :204。
- **复现与证据。** `R-scene-a-recover/topology-cmd_vel_safe.log:2` 在直接入口仍构建 / 启动时返回 `Unknown topic`，早期脚本退出。改为等待发现后，`R-scene-a-live/` 完成直接启动及首航点。 `R-core-scenes/host-bridge.jsonl:103` 和 :107 显示最新状态已禁止复位时，早期脚本仍根据历史 `can_reset_estop=true` 发了一次显式复位，M6 保持 ESTOP。已修正为核对连续的最新安全状态。两次诊断缺陷产生的失败不归为模块故障。

## 4. 本地工作区清洁核验

Windows 最终 `git status -s`：

```text
?? archive/
?? docs/
?? experiments/m1_sim_nav/gate1/
?? probes/
```

[已核实] `archive/`、`docs/`、`probes/` 都在运行前存在。按逐文件 `git status -s --untracked-files=all` 比较，Gate 1 目录外前后均为 137 条，新增和缺失均为空。保护范围里的 Git 跟踪文件无差异，M1 源码也未修改。WSL 的默认 Git 权限视图会显示 DrvFS 文件模式差异，用 `git -c core.filemode=false -c core.autocrlf=true diff HEAD --name-only` 复核为空。为验证原版 M6 启动脚本，保留其 Git 已忽略的 `ros2_ws/build/`、`ros2_ws/install/`、`ros2_ws/log/` 标准产物。未提交或推送。 [最终 Git 状态](./run-20261207-190659-269/git-after.log) · [逐项比较](./run-20261207-190659-269/git-outside-gate1-comparison.log)

[已核实] 最终进程快照中，WSL 无匹配的 Gazebo、Nav2、SLAM、M6 仲裁或 rosbridge 进程，Windows 无本轮相关 Python/WSL 客户端，WSL 和 Windows 都没有 TCP 9090 监听。 [WSL 清理复查](./run-20261207-190659-269/cleanup-wsl-final.log) · [Windows 清理复查](./run-20261207-190659-269/cleanup-windows-final.log) · [Windows CIM 与 TCP 二次核验](./run-20261207-190659-269/cleanup-windows-confirmation.log)

## 5. 留待研究者现场完成项

- 核心阻塞处理后，按闸门顺序补做场景 A `zone_A` 与返航、场景 B 及场景 E 的受控互锁，再接 M3 协议链和 M5 离线 `--bridge`。本报告登记的急停来自真实故障，看门狗保护记录可供排查。
- 研究者现场打开 Tkinter GUI，检查地图和机器人位姿、导航/返航、急停确认与安全复位的目视反馈。本轮未打开 Tkinter，未启动替代服务器。
- M3 真手摄像头验收由研究者完成。已核实 `C:\rescuebot_assets\models\gesture_recognizer.task` 缺失。待按团队资产口径补齐模型和 M3 运行依赖，再验收真实摄像头手势、帧率与延迟。本轮未启动摄像头，也没有把合成输入或历史实测计入结果。 [Windows 资产检查](./run-20261207-190659-269/step0-windows-inspect.log)
- Gate 2 再接 M2 视觉标注与 M4 流式语音、双对象交互。本轮所需的 Windows WebSocket 依赖已备好，M3 专用环境依赖和 Gate 2 资产未逐项验证。