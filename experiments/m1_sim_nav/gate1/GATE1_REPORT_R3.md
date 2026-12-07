# RescueBot-HRI Gate 1 第三轮无头验收

2026-12-07 · 主力机 · `fix/m1-gate1-stability` · `cb98c238ac70a9e71af28f085c77074ce4ee5c96`

## 1. 环境与时钟连续性

**Step 1–3 无头功能验收通过。** 同一 D3D12 仿真依次接入 M1、M6、M3 和 M5，完成场景 A、B、E 与 C 协议链。预检要求的 SLAM 启动无量程告警未达成，启动仍打印一次 `0.2 m / 0.2 m`，原因见第 4 节。

- Windows 11 构建 `10.0.26300.0`，PowerShell `7.7.0`，联调虚拟环境 `C:\rescuebot_envs\gate1_host`，Python `3.12.10`、`websockets 17.4`。WSL2 Ubuntu 22.04.5、ROS 2 Humble、Gazebo 11.10.2，GLX 识别 `D3D12 (NVIDIA GeForce RTX 5060 Laptop GPU)`。WSL 从 `/root/rescuebot_repo` 加载两处 M1 改动，实际安装的 `slam.yaml` 与工作树 SHA-256 一致。 [Windows 环境](./r3-environment-windows.log) · [WSL 环境与渲染](./r3-05-full/environment-wsl.log) · [M1 重建日志](./r3-build-m1.log)
- 只读检查确认 `systemd-timesyncd` 为 `masked/inactive`。WSL 本轮 **104.73 s** 的 native `/clock` 回调同时采集 UTC 与单调时间，两相邻采样的 UTC-单调偏移差为 **−2.406 至 +2.405 ms**，达到 200 ms 的跳变为 **0**。最终运行的 562 条 M6 状态中，Windows 收包 UTC 减 M6 报文 UTC 为 **0–13 ms**，中位数 **2 ms**，该差值包含消息传输和调度。 [时钟摘要 :153–169](./r3-audit-all.log) · [WSL 原始双时钟](./r3-05-full/native.jsonl)
- 进入场景后的全链窗口 **99.331 s**。WSL 原生 `/clock`、`/scan`、`/odom` 最大到达间隔分别 **47.893 / 119.074 / 53.720 ms**。Gazebo 原生 RTF **0.99 / 1.00 / 1.00**（最小/中位/最大，496 点），M6 `gazebo_rtf` **0.98 / 1.00 / 1.001**（99 点）。全链窗口意外 `node_fault` **0 次**。Windows 整机物理内存峰值 **23.183 GiB，约 74%**。RGB、Depth、CameraInfo 有 **577 个三路一致的仿真时间戳**。 [全链采样与行号](./r3-audit-all.log) · [RAM 原始样本 :110](./r3-05-full/host-memory.jsonl)
- 出发前先验证 Nav2 生命周期和 Action 已就绪，且原生传感器连续，再加入 M6。正式 M1 使用 `ruins.launch.py` 默认配置，RGB-D 保持运行；桥接地址 `ws://127.0.0.1:9090`，Windows 显式 `proxy=None, compression=None`。 [就绪证据 :2–4](./r3-05-full/m1-ready.log) · [M1 启动](./r3-05-full/m1-launch.log) · [M6 启动](./r3-05-full/m6-launch.log)

## 2. 执行命令与日志

从 Windows 仓库根目录执行，重新复现时给运行目录和日志取新名字。

```powershell
$g = 'experiments/m1_sim_nav/gate1'
$py = 'C:/rescuebot_envs/gate1_host/Scripts/python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -X utf8 "$g/invoke_wsl.py" "$g/r3-build-m1.log" bash /root/rescuebot_repo/experiments/m1_sim_nav/gate1/build_wsl.sh m1_sim_nav
python -X utf8 interfaces/validate_contract.py --self-test
& $py -X utf8 "$g/r3.py" "$g/r3-05-full" *> "$g/r3-05-console.log"
python -X utf8 "$g/r3_audit.py" "$g/r3-01-full" "$g/r3-02-full" "$g/r3-03-full" "$g/r3-04-full" "$g/r3-05-full"
```

`r3_launch.sh` 声明 `ROS_DOMAIN_ID=41`、`ROS_LOCALHOST_ONLY=1`、`GALLIUM_DRIVER=d3d12`、`MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA`、`RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets`，加载 `/root/m1-w14-build/install` 与 `/root/m6-gate1-build/install`。启动 `ros2 launch m1_sim_nav ruins.launch.py`，就绪后启动 `ros2 launch m6_arbitrator m6_arbitrator.launch.py use_sim_time:=true zones_path:=/root/rescuebot_repo/interfaces/zones.json`。WSL 在同步记录 `gz stats -p -w ruins` 和 ROS 原生回调。正式轮第 2、3 步执行的 Windows 命令如下，启动时序在主日志 :6172、:6209、:8041。

```powershell
& $py -X utf8 -m unittest discover -s host_app/m3_gesture -p 'test_*.py' -v
& $py -X utf8 host_app/m3_gesture/replay.py host_app/m3_gesture/synthetic_replay.jsonl
& $py -X utf8 host_app/m5_brain/main.py --bridge
```

M5 子进程的 `RESCUEBOT_API_KEY` 和 `OPENAI_API_KEY` 设为空以强制本地规则路径。

| 路径 | 内容 |
|---|---|
| [r3-05-full/](./r3-05-full/) | 正式全链运行。 `host-bridge.jsonl` 记录业务与 ROS 报文、场景断言和 Windows 单调时钟，`native.jsonl` 为 WSL 原生采样。另有 `environment-wsl.log`、`m1-ready.log`、`m1-launch.log`、`m6-launch.log`、`ros-log/`、`topology-*.log`、`m3-tests.log`、`m3-replay.log`、`m5-bridge.log`、`listener-wsl.log`、`host-memory.jsonl`、`stack-supervisor.raw/.log` 和 `cleanup-wsl.log`。 |
| [r3-01-full/](./r3-01-full/) · [r3-02-full/](./r3-02-full/) · [r3-03-full/](./r3-03-full/) · [r3-04-full/](./r3-04-full/) | 四次未完尝试原始输出，分别为启动诊断退出码、急停取样顺序、补扫到位取样时机，以及冷启动节点锁定。各轮控制台为父目录 `r3-01-console.log` 至 `r3-05-console.log`。 |
| [r3-audit-all.log](./r3-audit-all.log) · [r3-contract-self-test.log](./r3-contract-self-test.log) | 各轮原生采样、时钟差分、RTF、命令断言和契约自检汇总。 |

## 3. Step 1–3 逐项验收

表中 `host` 指 [正式轮 host-bridge.jsonl](./r3-05-full/host-bridge.jsonl)，行号为原始文件行号。测距和速度为仿真实测。

| 步骤 / 判据 | 结果 | 实测与证据 |
|---|---|---|
| 重建 M1，契约自检 | PASS | colcon 退出 0，安装文件 `min_laser_range: 0.20`。契约自检 12 个样例、10 个 Topic 和 zones 通过。 `r3-build-m1.log:52`、`environment-wsl.log:24–27`、`r3-contract-self-test.log:13`。 |
| SLAM 启动无最小量程告警 | FAIL | 仍出现一次 `minimum laser range setting (0.2 m)` 告警，双方显示为 0.2 m。 `m1-launch.log:166`。 |
| Step 1 · 速度拓扑与持续运行 | PASS | `/cmd_vel_safe` 唯一发布者为 M6，Gazebo 差速底盘订阅。`/cmd_vel_nav` 的 5 个发布端均由 Nav2 组件提供，M6 订阅。Step 1 独立 **59.223 s** 窗口三路最大间隔 **47.893 / 119.074 / 53.720 ms**，原生和 M6 RTF 最低 **0.99 / 0.98**，0 意外 `node_fault`。 `topology-cmd_vel_safe.log:5、7、23`、`topology-cmd_vel_nav.log:81、169`、host:6168–6169。 |
| A · 补扫、A 区、返航 | PASS | 补扫后 A 区目标栅格为自由。A 区与 home 分别用时 **6.984 s / 20.641 s**，Nav2 均 **SUCCEEDED (4)**，稳态位置误差 **0.136 / 0.139 m**。host:480、1123、1741、2297、2428–2430、3161、5344–5345。 |
| B · 真实动态近障 | PASS | 真实 Gazebo 障碍插入后，M6 报 `NAVIGATING/L1`、前向最小距离 **0.230 m**。Nav2 输入前向 **0.252 m/s**，相邻 M6 输出 **0.000 m/s**，两者在 Windows 侧相隔 **31 ms**。host:5379。 |
| E · 运动中 GUI 急停 | PASS | `NAVIGATING → ESTOP(gui_estop)`，Nav2 **CANCELED (5)**，首个零速后连续 37 条速度样本全零。Windows UTC 毫秒记录显示，发包至锁定 **4 ms**，至首个零速 **6 ms**，至 Cancel 终态 **10 ms**。单调记录中三者落在发送同一采样刻度。里程计达到近零并保持的首样本用时 **78 ms**，M6 停稳确认 **593 ms**。这是 Windows 端口到回传的观察时间。host:5557–5562、5687。 |
| E · 锁定拒绝与确认复位 | PASS | `resume`、`navigate_to`、`reset_estop(operator_confirm=false)` **3/3（100%）** 保持锁定、零速、无新增 Nav2 Goal。显式 `true` 后回到 `IDLE`。host:5757、5830、5900、5905。 |
| E · 实际断心跳与恢复 | PASS | 末条 Windows 侧心跳发出至观察到 `heartbeat_timeout` 为 **1110 ms**。恢复心跳期间仍保持锁定，确认复位后回 `IDLE`。host:6166。 |
| Step 2 · M3 单测及回放 | PASS | **11/11** 单测通过，合成回放 **81 样本、2 事件**。 `m3-tests.log:14–16`、`m3-replay.log:1–3`。 |
| C · M3 手势协议链 | PASS | 真实 `GestureFSM` 和 `bridge_client.GesturePublisher` 发送合成识别事件。 `Open_Palm → ESTOP`，锁定期的 `Victory` 保持锁定，显式 GUI 复位回 `IDLE`。 `Closed_Fist → PAUSED`、`Victory → NAVIGATING` 并恢复位移、`Thumb_Down → RETURNING → IDLE`。返航 Nav2 **SUCCEEDED**，位置误差约 **0.139 m**。host:6287–6291、6359、6436、6533–6535、6686–6689、6786–6789、7977、8035–8036。此项是手势协议联调。 |
| Step 3 · M5 合法语句 | PASS | “去东侧A区”得到 `navigate_to(zone_A, validated=true)` 与同会话 TTS。M6 接单、仿真前进，Nav2 **SUCCEEDED**，A 区位置误差 **0.134 m**。host:8227、8237、9642、9692、9694。 |
| Step 3 · M5 越界输入 | PASS | “去(99, 99)”输出 `reject, validated=false`，不发可执行移动任务。拒单后一秒的 29 条里程计样本最大绝对 `vx/wz` 为 **0.000126 m/s / 0.000134 rad/s**。host:9706、9709–9792。 |
| Step 3 · M5 与 M6 锁定冲突 | PASS | “去B区”带明确锁定理由拒单，“解除急停”同样得到 `reject, validated=false`。两次请求均保持 M6 锁定与零速，拒单 **2/2**。host:9850、9927。 |
| Step 3 · 忽略中间句 | PASS | 实际桥接注入 `is_final=false`，后续 3 s 观测窗口内 `/hri/task_cmd` 与 `/hri/tts_text` 均 **0 条**。host:10261、10268。 |

## 4. 剩余问题与试验修订

- **P2 · M1/SLAM Toolbox 量程浮点告警。** 已实装的 YAML 为 `double 0.20`，`LaserScan.range_min` 实测 **0.20000000298023224 m**。Humble 的上游实现直接比较二者，差约 **2.98×10⁻⁹ m** 仍会触发告警，两值均以一位小数显示。随后代码把 SLAM 最小量程设置为传感器报值。两处 M1 量程设置保留，告警未过滤。 [本次启动原文 :166](./r3-05-full/m1-launch.log) · [SLAM Toolbox 比较与取值实现](https://github.com/SteveMacenski/slam_toolbox/blob/humble/src/laser_utils.cpp#L96-L115)
- **P1 · 冷启动就绪。** `r3-04` 仅凭初始话题样本加入 M6，启动期发生一次 `node_fault` 并保持锁定，该次无导航指令。终轮编排增加 2 s 原生连续观测和 Nav2 lifecycle active 检查，启动后零新增 `node_fault`。M6 安全规则、阈值和源码保持原状。 [冷启动失败 :63](./r3-04-full/host-bridge.jsonl) · [终轮启动就绪](./r3-05-full/m1-ready.log)
- **P2 · 诊断取样。** `r3-01` 的环境查询误把 Gazebo 版本命令的退出状态当作启动失败。`r3-02` 在同一 Windows 单调刻度误纳入急停前一条速度，终轮改用同一话题内报文序列确认持续零速。`r3-03` 的 Nav2 已成功，过早读取位姿得到误差 0.163 m，终轮沿用 M1 独立回归的 0.55 s 停稳采样和原位姿容差。所有尝试均单独保留。 [各轮审计](./r3-audit-all.log)
- **P2 · 退出。** 独立清理快照曾短暂出现已退出的 Gazebo 僵尸条目。最终复查无残留。M5 在验收完毕后由 Windows 父进程终止，回收记录见 host:10269。

## 5. 工作区与进程清洁核验

```text
fix/m1-gate1-stability
 M ros2_ws/src/m1_sim_nav/config/slam.yaml
 M ros2_ws/src/m1_sim_nav/models/ruins_waffle/model.sdf
?? archive/
?? docs/
?? experiments/m1_sim_nav/gate1/
?? probes/
```

仅两处研究者指定的 M1 工作树差异。其余本轮产物位于 Gate 1 实验目录。 `archive/`、`docs/`、`probes/` 为已有未跟踪目录。只读模块和契约无跟踪文件差异，R1/R2 报告 SHA-256 前后一致，`git diff --check` 通过。无 commit 或 push。 [最终 Git 审计](./r3-final-git.log)

Windows/WSL 复查无本轮仿真、Nav2、M6、M5、桥接或采集进程。两端 TCP 9090 均已释放。 [WSL 清理](./r3-cleanup-wsl-final.log) · [Windows 清理](./r3-cleanup-windows-final.log)

## 6. 留待研究者现场验收

- Tkinter 四宫格 GUI 的目视操作、导航/返航、急停及确认复位。
- 将团队的 `gesture_recognizer.task` 放置于 `C:\rescuebot_assets\models\gesture_recognizer.task`，再进行真实摄像头手势、识别率与时延验收。本轮复查该路径缺失。现场摄像头指标独立于已完成的无头协议链。 [模型路径复查](./r3-environment-windows.log)