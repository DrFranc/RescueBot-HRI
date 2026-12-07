# RescueBot-HRI Gate 1 第二轮排障与复跑报告

2026-12-07，北京时间 · `fix/m1-gate1-stability` · 基线 `cb98c238ac70a9e71af28f085c77074ce4ee5c96`

## 1. P0-01 与 P1-03 根因证据与修复 diff 摘要

**P0-01 已定位到 WSL 实时钟周期性倒跳与 Gazebo 11 世界步进计时的交互。P1-03 已修复并通过静态验证。Gate 1 仍停在 Step 1 场景 A。**

### P0-01：校时使 Gazebo 世界步进等待

| 条件 | WSL 实时钟相对于单调时钟的位移 | 实际仿真表现与证据 |
|---|---|---|
| 正式 D3D12，M1 + M6，RGB-D 全开，三段补扫后去 A | **−2.497276 s** | `native.jsonl:3174–3175` 发生倒跳。Gazebo 原生统计停更 **2.729 s**，`/clock` 到达间隔 **2.957 s**，`/odom` **3.152 s**，`/scan` 在最后一个仲裁状态样本时已停更 **3.609 s**。原生监测的 Nav2 Action 在发现后 **149/149** 次仍就绪。M6 进入 `ESTOP(node_fault)` 并取消 A 区目标。 [正式轮原生日志](./r2-03-motion/native.jsonl) |
| llvmpipe 软件渲染诊断对照，保留同一 RGB-D、物理参数和安全链 | **−2.503957 s** | `native.jsonl:3294–3295` 发生倒跳，`/clock`、`/scan`、`/odom` 分别停更 **2.524 / 2.604 / 2.538 s**，Nav2 取消 A 区目标。此轮仍有三路 RGB-D 消息。 [软件渲染确认](./r2-04-software-diagnostic/render-control.log) · [对照原生日志](./r2-04-software-diagnostic/native.jsonl) |
| D3D12 独立 M1 `nav_check.py`，无 M6、无 Windows 桥接 | **6 次**，幅度 **−2.400 至 −2.491 s**，相邻 **32.087–32.417 s** | `/clock`、`/scan`、`/odom` 最大到达间隔分别 **2.824 / 3.947 / 2.917 s**。独立路线功能验收最后完成。 [时钟差分与行号](./r2-final-clock-analysis.log) · [M1 独立日志](./r2-05-m1-regression/nav-check.log) |

- [已核实] `systemd-timesyncd` 当时的 NTP 轮询周期为 **32 s**。对 PID 139 的只读跟踪捕获两次成功的 `clock_adjtime(CLOCK_REALTIME, ADJ_SETOFFSET …)`。第二次调用前的 WSL 实时时间戳为 `1796645573.055193`，与独立 M1 原生日志 :17582 的倒跳前时间相隔约 **14 ms**。`:17583` 随即记录约 **−2.485 s** 的位移。两个联调窗口的 Windows UTC 与 Windows 单调时钟也做了同样的差分，均无相应的跳变。 [WSL 同步状态](./r2-timesync-status.log) · [时间调整系统调用 :18–19](./r2-timesync-syscalls.log) · [M1 原生日志 :17582–17583](./r2-05-m1-regression/native.jsonl)
- [已核实] Gazebo Classic 11 的 `World::Step()` 在更新前根据实时钟计算剩余休眠时间，Linux `Time::GetWallTime()` 从 `CLOCK_REALTIME` 取时。倒拨使世界步进休眠被拉长，传感器更新和 Gazebo 统计同步中断。D3D12 轮故障前后进程存活，采样的 GPU 后端替换为 llvmpipe 后仍重现；两轮复现前均未运行 Nav2 Backup。原生 `gz stats` 也有缺口，使单一 ROS 2 QoS 拥塞不足以解释停步。相机插件对其自身单独性能的影响未量化。 [Gazebo World::Step 源码](https://github.com/gazebosim/gazebo-classic/blob/gazebo11/gazebo/physics/World.cc) · [Gazebo Time::GetWallTime 源码](https://github.com/gazebosim/gazebo-classic/blob/gazebo11/gazebo/common/Time.cc)
- **处理决定。** 按 Handoff 的环境层止损条件，P0 没有提交 M1 修复 diff。保留原 WSL 校时配置、物理步长、RGB-D 与 M6 的互锁参数。时间校正为何持续达到数秒还需主力机环境层排查。正式连续稳定性判据仍失败。

### P1-03：近距回波与底盘碰撞体的几何吻合

- [已核实] `ros2_ws/src/m1_sim_nav/models/ruins_waffle/model.sdf:10` 的底盘盒中心和 :52 的雷达在 x/y 平面中心重合。盒宽 0.265 m，半边 0.1325 m，半对角约 0.1874 m。URDF :9、:15–16 与 SDF 的雷达平移对齐。改前采到前 11 仿真秒内 624 个前向近距波束，`r·cos(θ)` 中位数 **0.132222 m**，相对 0.1325 m 的绝对偏差中位数 **0.003039 m**。[推论] 回波强烈支持来自底盘平面。未直接采到每束射线的碰撞对象 ID。 [改前数据与汇总](./r2-01-baseline/native.jsonl) · [两组采样摘要](./r2-final-samples.log)
- **修复。** 仅修改 `model.sdf:59`，把雷达最小测距从 `0.12` 改为 `0.20 m`。它高于底盘盒半对角，低于 **0.25 m** 防撞阈值。前向 **0.20–0.25 m** 仍可检出，低于 **0.20 m** 的外部目标超出该雷达有效量程。本轮实测障碍为 **0.216 m**。话题类型、坐标、频率、QoS、RGB-D 配置和 M6 阈值保持契约口径。

```text
 ros2_ws/src/m1_sim_nav/models/ruins_waffle/model.sdf | 2 +-
 1 file changed, 1 insertion(+), 1 deletion(-)
```

| 100 帧静止比较 | 前向最小有效距离 | 误报帧 | 静止期间进入 `L1` 次数 | 插入真实 Gazebo 碰撞体 |
|---|---:|---:|---:|---|
| 改前 `range_min=0.12 m` | 0.120 m | **15/100** | **4** | **0.211 m**，触发 L1 |
| 改后 `range_min=0.20 m` | 1.290 m | **0/100** | **0** | **0.216 m**，触发 L1，删除后回到 `IDLE/NONE` |

原始记录为改前 `host-bridge.jsonl:979、1011`，改后 `host-bridge.jsonl:930、944`。障碍体由真实 Gazebo `/spawn_entity` 插入并经原激光链路检测。静止试验验证检出，动态速度截断属于场景 B。 [改前日志](./r2-01-baseline/host-bridge.jsonl) · [改后日志](./r2-02-lidar-fixed/host-bridge.jsonl)

## 2. 环境与执行摘要

Windows 11 构建 `10.0.26300.0`，PowerShell 7.7.0，专用 Windows Python `C:\rescuebot_envs\gate1_host\Scripts\python.exe`。WSL2 Ubuntu 22.04.5、ROS 2 Humble、Gazebo 11.10.2（`libgazebo11 11.10.2+dfsg-1`）。WSL 统一从 `/root/rescuebot_repo` 工作。正式 M1 从 `/root/m1-w14-build` 安装层启动，M6 使用 `/root/m6-gate1-build` 安装层。正式运行声明 `ROS_DOMAIN_ID=41`、`ROS_LOCALHOST_ONLY=1`、`GALLIUM_DRIVER=d3d12`、`MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA`、`RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets`。Windows 回环连接显式 `proxy=None, compression=None`。 [首轮环境核验](./run-20261207-190659-269/step0-wsl-inspect.log) · [本轮 WSL 时钟与版本](./r2-clock-context.log)

| 轮次 | Gazebo 原生 RTF 最小 / 中位 / 最大 | M6 RTF 最小 / 中位 / 最大 | Windows 物理内存采样峰值 |
|---|---|---|---|
| 改前静止 | 原生统计未成功出首包，基线保留 | 0.980 / 1.000 / 1.000，11 样本 | 21.787 GiB，70% |
| 改后静止 | 0.85 / 0.99 / 0.99，58 样本 | 0.960 / 0.980 / 1.001，11 样本 | **27.718 GiB，89%** |
| 正式导航 | 0.86 / 0.98 / 0.99，116 样本 | **0.000 / 0.979 / 0.997**，22 样本 | 27.403 GiB，88% |
| 软件对照 | 0.64 / 0.98 / 0.99，127 样本 | **0.000 / 0.979 / 0.997**，22 样本 | 27.210 GiB，87% |
| 独立 M1 回归 | 0.18 / 0.98 / 0.99，870 样本 | 无 M6 | 无 Windows RAM 样本 |

静止行按桥接观察窗口统计，运动与回归行的原生 RTF 使用已收到、未暂停且仿真时间 ≥ 2 s 的样本。停步期间原生统计流本身有缺口，另按单调到达间隔报告。宿主机 RAM 为 Windows 整机物理内存每秒采样的最大值，总量约 31.12 GiB。首个基线发生 Gazebo 统计进程在世界建立前启动的问题，后续改为收到 `/clock` 后显式指定 `gz stats -p -w ruins`。 [各轮数据](./r2-final-samples.log) · [完整原生差分](./r2-final-clock-analysis.log)

**执行与复现命令。** 从 Windows 仓库根目录执行。程序拒绝覆盖现有运行目录，重复实验请给新目录名。

```powershell
$g = 'experiments/m1_sim_nav/gate1'
$py = 'C:/rescuebot_envs/gate1_host/Scripts/python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
git switch -c fix/m1-gate1-stability refs/heads/main
# p1-base 原始基线于修改之前执行
& $py -X utf8 "$g/r2.py" "$g/r2-01-baseline" p1-base
python -X utf8 "$g/invoke_wsl.py" "$g/r2-02-build-m1.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/build_wsl.sh m1_sim_nav
& $py -X utf8 "$g/r2.py" "$g/r2-02-lidar-fixed" p1-fixed
& $py -X utf8 "$g/r2.py" "$g/r2-03-motion" p0
& $py -X utf8 "$g/r2.py" "$g/r2-04-software-diagnostic" p0-sw
python -X utf8 "$g/invoke_wsl.py" "$g/r2-05-regression-console.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/r2_regression.sh r2-05-m1-regression
python -X utf8 "$g/invoke_wsl.py" "$g/r2-timesync-syscalls.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/r2_time_trace.sh
python -X utf8 interfaces/validate_contract.py --self-test
python -X utf8 "$g/r2_clock_analysis.py" "$g/r2-03-motion" "$g/r2-04-software-diagnostic" "$g/r2-05-m1-regression"
python -X utf8 "$g/r2_summary.py" "$g/r2-01-baseline" "$g/r2-02-lidar-fixed" "$g/r2-03-motion" "$g/r2-04-software-diagnostic"
```

常规联调命令由 `r2_launch.sh` 依序执行 `ros2 launch m1_sim_nav ruins.launch.py` 与 `ros2 launch m6_arbitrator m6_arbitrator.launch.py use_sim_time:=true zones_path:=/root/rescuebot_repo/interfaces/zones.json`。独立回归依据 M1 README 开启 `enable_local_relay:=true` 并用 `nav_check.py --candidate <新目录>/zones_candidate.json --trace <新目录>/nav_trace.csv`。两种试验分别启动、清理，候选坐标文件只落在实验目录。

| 原始日志路径（相对于本报告） | 证据内容 |
|---|---|
| [r2-01-baseline/](./r2-01-baseline/) · [r2-02-lidar-fixed/](./r2-02-lidar-fixed/) | 静止 100 帧、插入真实障碍、前后原始话题、RAM、ROS 图与退出记录。构建见 `r2-02-build-m1.log`。 |
| [r2-03-motion/](./r2-03-motion/) · [r2-04-software-diagnostic/](./r2-04-software-diagnostic/) | `native.jsonl` 同时记录 WSL 单调和实时钟、ROS 到达、RGB-D、Gazebo 统计、Nav2 readiness 与每线程 CPU ticks/等待点。`host-bridge.jsonl`、`host-memory.jsonl` 记录 Windows 观测。节点输出位于 `m1-launch.log`、`m6-launch.log`、`ros-log/`，另有 `topology-*.log`、`listener-wsl.log`、`cleanup-wsl.log`、`stack-supervisor.raw/.log`、`native-console.log`、`native-gz-stderr.log`。软件渲染启动副本和渲染确认只在本轮目录。 |
| [r2-05-m1-regression/](./r2-05-m1-regression/) · [独立回归终端](./r2-05-regression-console.log) | 原版 M1 `nav-check.log`、轨迹 `nav_trace.csv`、候选区文件、Launch/ROS 日志、原生采样和清理记录。 |
| [r2-timesync-syscalls.log](./r2-timesync-syscalls.log) · [校时日志](./r2-timesync-journal.log) · [同步状态](./r2-timesync-status.log) | 时钟调整追踪、轮询周期与服务启动日志。`r2-clock-context.log`、`r2-wsl-tools.log`、`r2-debugger-check.log`、`r2-gz-help.log` 保存只读环境检查。 |
| [二轮样本汇总](./r2-final-samples.log) · [二轮时钟汇总](./r2-final-clock-analysis.log) · [契约回归](./r2-contract-self-test.log) | `r2-01-console.log` 至 `r2-04-console.log` 保存 Windows 入口退出输出，`r2-03-analysis.log`、`r2-04-analysis.log`、`r2-clock-analysis.log` 保存中间分析。Git 和清理见第 5 节。 |

## 3. Gate 1 第二轮逐项验收结果表

| 项目 | 状态 | 核心指标、证据 |
|---|---|---|
| Step 0 · 本地分支、M1 构建与契约回归 | PASS | 分支从指定 `cb98c23` 切出，M1 重建退出 0。契约本轮 12 个示例、10 个 Topic 加磁盘 zones 全通过。 `r2-final-git.log:2–5`、`r2-02-build-m1.log:52`、`r2-contract-self-test.log:13`。 |
| Step 1 · 速度图、Windows 真桥接、心跳 | PASS | `/cmd_vel_safe` 发布者 1 个 M6，底盘为订阅方。`r2-03-motion/topology-cmd_vel_safe.log:5、7、23`。2 个运动轮各记录 1 次启动心跳锁定和 1 次显式确认复位，之后实际开始导航。 `r2-final-clock-analysis.log:14–15、31–32`。 |
| Step 1 · 100 帧静止与 0.25 m 内实物检出 | PASS | 0/100 帧误报、0 次 L1 误触发，受控障碍回报 0.216 m/L1。 `r2-02-lidar-fixed/host-bridge.jsonl:930、944`。 |
| Step 1 · A 补扫 | PASS | 正式 D3D12 轮完成 (0.55, 0)、(1.80, 1.10)、(2.525, 1.28) 三段，Nav2 状态均 **4**，位置误差 **0.155 / 0.069 / 0.117 m**。 `r2-03-motion/host-bridge.jsonl:469、1384、1962`。 |
| Step 1 · A 区到达、返航、连续性 | FAIL | A 区目标开始后触发 `node_fault`，状态 **5 / CANCELED**，正式返航未发出。原生到达间隔突破 500 ms，M6 遥测最低 **0.000**，未达到持续 RTF ≥ 0.7。 `r2-03-motion/host-bridge.jsonl:2140–2141`、`native.jsonl:3191、3203、3226、3230`。 |
| Step 1 · 场景 B 动态 L1 正向截断或窄道重规划 | BLOCKED | 受控障碍只做了静态检出。动态速度对比与窄道场景待复跑。 |
| Step 1 · 场景 E 四项 | BLOCKED | 运动中 GUI 急停刹停耗时、三项锁定拒绝率、显式解锁、主动断心跳及恢复均未正式验收。故障触发 Cancel、启动期复位和下列 M1 单测数据有各自原始记录。 |
| Step 2 · 场景 C，M3 单测、回放、四类手势协议链 | BLOCKED | Step 1 拦截，M3 单测、回放和 WebSocket 注入均未执行。 |
| Step 3 · M5 `--bridge`、合法导航、越界、锁定冲突与中间句 | BLOCKED | Step 1 拦截，M5 与 ASR 输入均未启动。 |
| 独立回归 · 原版 M1 `nav_check.py` | PASS | 完成 11 个补扫点和 5 个目的地，5 个均 **SUCCEEDED**。到 A 区误差 **0.1356 m**，返航误差 **0.1421 m**。独立 Nav2 Cancel 响应 **1.45 ms**，至首个零 `/cmd_vel_nav` **15.62 ms**，用作 M1 单模块回归。程序退出 0，时间连续性见场景 A 单独判据。 `r2-05-regression-console.log:3–23`。 |
| 独立回归 · RGB-D 契约 | PASS | 改后静态轮实际收到 RGB `rgb8`、深度 `32FC1`、CameraInfo，均为 **640×480**、`camera_optical_frame`。三个话题共有 **90 个一致的仿真时间戳**，原生图确认发布者 `ruins_rgbd` 为 BestEffort。KeepLast/深度 1 来自未改动的 `model.sdf:116–118`。 `r2-02-lidar-fixed/native.jsonl:103、106、117、1987`。 |

## 4. 剩余问题清单（P0 / P1 / P2）

- **P0 · 主力机 WSL / Gazebo 运行环境。** 时钟问题仍会重复出现，等待一次初始同步不足以消除。环境层方案一是由研究者复审主力机的校时路径，实测多个 32 s 周期的 Windows 与 WSL UTC/单调时钟差分，消除周期性的阶跃且保留跨端 UTC 对齐。方案二是审查 Gazebo 仿真节流改用单调时钟的独立运行时改动，保留消息时间和既有测试口径。任一方案生效后，需在 D3D12 真栈重新执行场景 A，实际检查 `/clock`、`/scan`、`/odom` 最大间隔 < 500 ms、两个 RTF 口径和 0 意外 `node_fault`，再推进 B/E/M3/M5。根因复现入口见第 2 节，原始故障时钟 :3174–3175、仲裁 :3191。
- **P1 · M6 冷启动竞争。** 两个运动诊断轮各有一次 `heartbeat_timeout`，均通过一次安全条件满足后的 `reset_estop(operator_confirm=true)` 回到正常状态。启动顺序与 M6 实现保持原状。 `r2-03-motion/host-bridge.jsonl:128、147`，`r2-04-software-diagnostic/host-bridge.jsonl:209、211`。
- **P1 · M1 新地图补扫。** 正式轮补扫三段完成，原版 M1 路线全部通过。每次冷图仍依据实时占据栅格选择观测点，`allow_unknown: false` 保持不变。P0 使正式 A/返航可重复性仍待验。
- **P2 · M1 SLAM 参数日志。** 激光量程上调后 SLAM Toolbox 启动报告其请求最小距离与实际 0.20 m 量程不一致，地图和独立导航回归均成功。复查入口为 `m1_sim_nav/config/slam.yaml:13` 附近和 `r2-03-motion/m1-launch.log:165`。本轮只保留单行传感器修复。
- **P2 · 退出阶段进程回收。** 某些运行的即时清理快照短暂出现退出后的 Gazebo 僵尸项，最终复查已消失。见 `r2-05-m1-regression/cleanup-wsl.log:2` 和第 5 节。

## 5. 本地工作区与进程清洁核验

```text
fix/m1-gate1-stability
 M ros2_ws/src/m1_sim_nav/models/ruins_waffle/model.sdf
?? archive/
?? docs/
?? experiments/m1_sim_nav/gate1/
?? probes/
```

Git 跟踪文件仅 M1 的 `model.sdf` 有变化，`git diff --check` 通过。其余本轮诊断、数据和报告都位于 Gate 1 允许目录。第一轮 `GATE1_REPORT.md` 与历史日志保留。未提交、未推送。M1 工作树修复保留给研究者复审。 [Git 最终状态](./r2-final-git.log)

最终 WSL 无负责本轮的 Gazebo、Nav2、仲裁、rosbridge、时钟追踪或采样进程，Windows Gate 1 相关进程计数 **0**，Windows/WSL 的 TCP 9090 监听均为空。 [WSL 最终检查](./r2-cleanup-wsl-final.log) · [Windows 最终检查](./r2-cleanup-windows-final.log)

## 6. 留待研究者现场完成项

- 系统时钟问题处理且 Step 1–3 按顺序过闸后，执行 Tkinter 四宫格 GUI 的目视检查，现场操作导航、返航、急停和确认复位。
- 将团队 M3 模型放到 `C:\rescuebot_assets\models\gesture_recognizer.task` 后做真实摄像头验收，记录真实手势成功率、帧率与延迟。该文件上轮核对缺失，本轮未新增模型或调用物理摄像头。 [上轮资产检查](./run-20261207-190659-269/step0-windows-inspect.log)