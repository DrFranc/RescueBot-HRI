# EXPERIMENTS

## EXP-001（2026-11-24 执行，2026-11-25 复盘）：主力机 WSL2 ROS 2 仿真与跨端感知/语音最小可行基线探针
- **状态**：已完成并复盘
- **结果分类**：**初步支持**（通过阶段 4 工程门禁；全部预先判定阈值均满足，同时暴露出 3 项需在正式工程中治理的约束）
- **待验证假设**：
  1. 主力机（Windows + RTX 5060 Laptop）上，WSL2 (Ubuntu 22.04) + ROS 2 Humble + Gazebo (TurtleBot3 + Nav2) 可启用 GPU 渲染并维持 RTF ≥ 0.7；
  2. Windows 宿主机运行 MediaPipe Hands 与 FunASR (`SenseVoiceSmall` + `fsmn-vad`)，通过 `rosbridge_websocket` 向 WSL2 ROS 2 收发事件，在联合并发负载下满足：视觉单帧 P95 < 100 ms、ASR 实时率 RTF < 0.5、跨端单向延迟（RTT/2）< 20 ms 且零丢包。
- **竞争解释／关键干扰因素**：
  - RTX 5060 Laptop（Blackwell `sm_120`）CUDA 版本不匹配导致静默回退 CPU → **已排除**：脚本显式校验 `torch.cuda.get_arch_list()` 含 `sm_120`、执行 CUDA 张量断言并核查 SenseVoice 与 FSMN-VAD 全部参数张量均位于 `cuda:0`；
  - WSLg 退化为软件渲染（llvmpipe）→ **已排除**：通过 `GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA` 实测 OGRE 渲染器为 `D3D12 (NVIDIA GeForce RTX 5060 Laptop GPU)`；
  - 并发负载未真正覆盖采样窗口 → 首轮 `logs/C-cuda/` 因 ASR 启动慢未覆盖 30 s 窗口（`host_workloads_span_planned_window: false`），已保留作排查记录，正式结论采用复测 `logs/C-cuda-repeat/`（`host_workloads_span_planned_window: true`，窗口内含 757 帧手部检出）。
- **环境／依赖／执行命令**：
  - **硬件与系统**：Windows 11 (`10.0.26200.9974`)、16 逻辑核 CPU、31.1 GiB RAM（31866 MiB）、NVIDIA GeForce RTX 5060 Laptop GPU（驱动 `621.24`，Compute Capability `12.0 / sm_120`，显存 `8151 MiB`）；WSL 2.7.11.0（WSLg 1.0.73.2，Ubuntu 22.04）。
  - **软件栈**：ROS 2 Humble + Gazebo 11.10.2 + Nav2 + `rosbridge_suite`；Python 3.12.10、MediaPipe `0.10.21`、OpenCV `4.11.0`、FunASR `1.3.26`、PyTorch `2.8.0+cpu`（CPU 对照）与 `2.8.0+cu128`（CUDA 12.8 对照，非 ONNX）。
  - **完整复现命令与脚本**：见 `probes/exp001/README.md` 及 `probes/exp001/*.py`、`wsl_ros.sh`。
- **原始日志与结果文件位置**：
  - 环境与渲染：`probes/exp001/logs/windows-environment.log`、`A-ros-startup-diagnostic.log`
  - 测试 A（仿真单跑）：`A-goal.json`、`A-sim.json`、`A-host.json`、`A-gazebo-native-check.csv`
  - 测试 B（视觉与语音）：`capture-20261124-224157/vision.json`、`B-asr-cpu.json`、`B-asr-cuda.json`（基于 `audio/capture-20261124-223727/` 3 条实录 WAV，各 3.0 s，16 kHz 单声道）
  - 测试 C（桥接与满载并发）：`C-bridge-preflight.json`、`C-cuda-repeat/{overlap,sim,host,bridge,vision,asr}.json`、`C-gazebo-native-check.csv`（无效首轮保留于 `C-cuda/`）
- **实际结果（全部核自原始 JSON/CSV）**：
  1. **测试 A（WSL2 Gazebo + Nav2 独立基线，30 s 窗口）**：
     - 渲染器：`D3D12 (NVIDIA GeForce RTX 5060 Laptop GPU)`；导航目标 `[-1.55, -0.5]` 成功执行并到达（`status=4, succeeded=true`，耗时 `1.91 s`）。
     - 仿真 RTF：ROS `/clock` 30 s 保守窗口口径 **0.88**（`sim_progress=26.4 s`）；Gazebo 原生 `gz stats` 实测 **1.00**。
     - 资源：WSL CPU 均值 `17.1%`、WSL RAM P95 `1668 MiB`（Gazebo RSS `914 MiB`）；宿主机 CPU 均值 `42.4%`、RAM P95 `24.05 GiB`、RTX 5060 显存 P95 `1797 MiB`（峰值 `1806 MiB`）。
  2. **测试 B1（宿主机 MediaPipe Hands，CPU，真实摄像头 `dshow`，200 帧对照）**：
     - `640×480`：纯推理 P50 = **15.70 ms** / P95 = **22.27 ms**（64.0 FPS）；采集到结果 P50 = **32.26 ms** / P95 = **48.16 ms**（29.59 FPS）；手部检出率 **198/200（99.0%）**。
     - `320×240`（640 采集后显式下采样）：纯推理 P50 = **15.34 ms** / P95 = **16.44 ms**（70.3 FPS）；采集到结果 P50 = **32.08 ms** / P95 = **48.13 ms**（29.65 FPS）；手部检出率 **160/200（80.0%）**。
  3. **测试 B2（宿主机 FunASR `fsmn-vad` + `SenseVoiceSmall`，3 条 3.0 s 实录中文指令，3/3 准确转写）**：
     - **CPU (`torch 2.8.0+cpu`, 4 线程)**：总 RTF = **0.0990**（最大 `0.1083`），单条耗时 P50 = **307.6 ms** / P95 = **323.1 ms**，进程 RSS P95 = `3156 MiB`。
     - **CUDA (`cuda:0`, `torch 2.8.0+cu128`, `sm_120`)**：总 RTF = **0.0252**（最大 `0.0355`，约 **3.9× 加速**），单条耗时 P50 = **61.6 ms** / P95 = **101.9 ms**，PyTorch 峰值显存分配 `925.6 MiB`，整卡显存 `1540 → 2573 MiB`，进程 RSS P95 = `3857 MiB`。
  4. **测试 C（跨端桥接与全栈并发压测：`C-cuda-repeat/`，30 s 重叠窗口）**：
     - **仅仿真预检桥接（`C-bridge-preflight.json`）**：100/100 有效回执（0% 丢包），RTT/2 P50 = **1.51 ms** / P95 = **1.86 ms**（最大 `34.55 ms`，1 个样本 ≥ 20 ms）。
     - **全并发窗口（Gazebo+Nav2 + MediaPipe 640×480 + 连续循环 CUDA ASR 353 次 + rosbridge 100 事件）**：
       - Gazebo RTF：`/clock` 窗口口径 **0.843**（较 A 仅降 0.037），Gazebo 原生 `gz stats` **0.96–0.98**（远高于 ≥ 0.7 阈值）；
       - 跨端桥接：100/100 有效回执（**0% 丢包**），RTT/2 P50 = **2.16 ms** / P95 = **3.01 ms** / 最大 **4.24 ms**（0 个样本 ≥ 20 ms）；
       - 并发视觉（640×480，n=2681）：纯推理 P50 = **18.60 ms** / P95 = **29.47 ms**；采集到结果 P50 = **32.24 ms** / P95 = **50.08 ms**（29.60 FPS，远低于 100 ms 上限）；
       - 并发 ASR（CUDA，n=353）：总 RTF = **0.0510**（最大 `0.0971`，P50 = `149.9 ms` / P95 = `207.2 ms`，远低于 0.5 阈值）；
       - **资源告警观察**：RTX 5060 显存峰值仅 **2951 / 8151 MiB（36.2%，余量充裕）**；但宿主机 CPU 均值飙升至 **80.7%**（连续满载循环 ASR 占 3.6 核）、宿主机 RAM 达 **28.4 / 31.1 GiB（~91%，PyTorch ASR 进程常驻 ~3.8 GiB）**。
- **结论、替代解释与局限**：
  - **可支持结论**：三层“WSL2 (Mesa D3D12 NVIDIA) + Windows 宿主机 + 跨端 rosbridge”架构在 RTX 5060 Laptop 上完全可行且实时性余量充足，无需切换双机或 Webots 退路。
  - **关键意外发现**：
    1. MediaPipe Hands 从 `640×480` 降到 `320×240` 对 P50 耗时几乎无收益（15.70 → 15.34 ms，且受 30 FPS 相机采集帧率限制端到端均为 ~32 ms），却导致手部检出率从 99% 暴跌至 80%（因 MediaPipe 内部已对掌部/ROI 裁剪缩放，外层降分辨率只损失了远/小手检测质量）→ **推翻“对 MediaPipe 盲目降分辨率”的朴素设想**，M3 应保持 `640×480`，而把降分辨率策略留给机载 YOLO（M2）。
    2. 真正的系统瓶颈不是显存（仅用 36%），而是**宿主机内存（并发 91%）与无门控 ASR 持续循环导致的 CPU 占用（80.7%）**。
    3. `sim_sample.py` 测得的 RTF（0.88 / 0.843）低于 Gazebo 原生 `gz stats`（1.00 / 0.96–0.98），因脚本以固定 30 s 墙钟作分母且存在 1.97–2.49 s 的 `/clock` 尾隙/轮询间隔，属于**保守下界**。
    4. Windows 下中文路径会导致旧版 MediaPipe 加载失败，需采用纯 ASCII 路径（`subst` 或独立英文模型目录）。
  - **局限性（未覆盖项）**：本次探针尚未纳入 **M2（机载 YOLO 灾情检测）**、**流式分块 ASR + 背景加噪 CER**、**流式 TTS** 与 **云端 LLM API**；测试 C 中 ASR 为 100% 连续循环压力（高于实际 VAD 门控下的偶发触发负载）。
- **下一步行动**：
  - **决策：继续**（过阶段 4 门禁，记录 `ADR-002`）。
  - 立即将上述实测数据回填至 11-26 两份报告与 11-27 汇报 PPT；第 14 周（W14）正式开发启动时即配置 `.wslconfig` 内存上限、M3 保持 `640×480`、M4 采用 VAD 事件驱动触发并评估 ONNX Runtime 以降低 PyTorch 3.8 GiB 内存常驻。

---

## EXP-002（2026-12-07 执行并复盘）：主力机 Gate 1 骨架联调无头全链路验证（`M1 → +M6 → +M3协议链 → +M5`）
- **状态**：无头自动化闭环已完成（3 轮迭代：R1 暴露故障 → R2 定位根因并修 P1-03 → R3 解除时钟冲突全绿过闸）；现场 Tkinter GUI 与真手摄像头验收待研究者实操补齐
- **结果分类**：**初步支持**（Gate 1 无头全链路 Step 0–3 及场景 A / B / C协议链 / E 全部通过；保留 R1/R2 失败记录，不以无头手势协议链冒充真实摄像头 F1/帧率）
- **待验证假设**：
  1. 正式联调栈（`M1` 废墟仿真/SLAM/Nav2 + `M6` 7 态仲裁/L0–L3 互锁/`rosbridge_websocket`）在主力机 D3D12 真实环境与 RGB-D 全开条件下，能稳定维持 `/cmd_vel_safe` 唯一底盘入口、RTF ≥ 0.7、RAM ≤ 92%，并通过场景 A（建图导航与返航）、场景 B（L1 近距防撞）与场景 E（L0 急停锁定与显式复位）；
  2. 增量接入 `M3` 手势状态机/桥接协议链与 `M5` 离线 `--bridge` 任务大脑后，跨端 JSON 契约、越界拦截、中间句忽略与 L0 锁定期拒单全部成立。
- **竞争解释／关键干扰因素（经 R1→R2 逐一排除与核实）**：
  - **R1 暴露 P0-01（场景 A 26.2 s 处 Gazebo 传感流停更 > 1 s 触发 `node_fault`）**：R2 切换 `llvmpipe` 软件渲染对照仍复现，并用 `strace` 跟踪 WSL2 PID 139 捕获铁证——Windows 宿主机时间较 `ntp.ubuntu.com` 快 ~2.5 s，导致 WSL2 `systemd-timesyncd` 每 32 s 调用 `clock_adjtime(CLOCK_REALTIME, ADJ_SETOFFSET)` 回拨 `-2.5 s`，致使 Gazebo 11 `World::Step()`（基于 `CLOCK_REALTIME`）休眠停步 2.5–3.6 s。在 WSL2 执行 `systemctl mask --now systemd-timesyncd` 后，40 s 静态核验与 R3 104.73 s 运行均实现 **0 次跳变**（UTC-单调偏移差 `-2.406 ~ +2.405 ms`），彻底排除显卡/RGB-D 拖垮假说。
  - **R1 暴露 P1-03（静止起点 12/89 帧出现 `0.123–0.136 m` 近距回波误触发 L1）**：R2 核实 624 个近距波束 `r·cos(θ)` 中位数为 `0.132222 m`，吻合 `model.sdf:10` 底盘碰撞盒半宽 `0.1325 m`（原 `<range><min>0.12</min>` 小于底盘半宽）。将 `model.sdf:59` 与 `slam.yaml:13` 最小量程上调至 `0.20 m`（严格低于 L1 的 `0.25 m` 阈值）后，100 帧静止误报由 **15/100 → 0/100**、L1 误触发由 **4 次 → 0 次**，插入真实 `0.216 m` Gazebo 障碍仍正常触发 L1。
- **代码 Commit、环境与执行命令**：
  - **基线与分支**：基于 `main`（`cb98c238ac70a9e71af28f085c77074ce4ee5c96`），修复位于本地分支 `fix/m1-gate1-stability`（仅改 `ros2_ws/src/m1_sim_nav/models/ruins_waffle/model.sdf:59` 与 `ros2_ws/src/m1_sim_nav/config/slam.yaml:13`，只读模块 0 改动）。
  - **环境**：Windows 11 (`10.0.26300.0`)、独立环境 `C:\rescuebot_envs\gate1_host`（Python `3.12.10`、`websockets 17.4`、`pillow 13.0.0`）；WSL2 Ubuntu 22.04.5、ROS 2 Humble、Gazebo 11.10.2、`rosbridge-server 2.0.8`、GLX `D3D12 (NVIDIA GeForce RTX 5060 Laptop GPU)`、`systemd-timesyncd` 已 `masked/inactive`。
  - **复现命令与脚本**：见 `experiments/m1_sim_nav/gate1/GATE1_REPORT.md`、`GATE1_REPORT_R2.md`、`GATE1_REPORT_R3.md`。
- **原始日志与报告位置**：
  - 三轮结构化报告（入 Git）：`experiments/m1_sim_nav/gate1/GATE1_REPORT.md`（R1）、`GATE1_REPORT_R2.md`（R2）、`GATE1_REPORT_R3.md`（R3）
  - 原始运行日志（本地存档，不入 Git）：`experiments/m1_sim_nav/gate1/run-20261207-190659-269*/`、`r2-*/`、`r3-05-full/`
- **实际结果（R3 正式全链单次连续窗口 `99.331 s`，核自 `GATE1_REPORT_R3.md`）**：
  1. **稳定性与资源**：WSL 原生 `/clock` / `/scan` / `/odom` 最大到达间隔 **47.893 / 119.074 / 53.720 ms**；Gazebo 原生 RTF **0.99 / 1.00 / 1.00**（496 点）、M6 `gazebo_rtf` **0.98 / 1.00 / 1.001**（99 点）；意外 `node_fault` **0 次**；Windows 物理内存峰值 **23.183 GiB（约 74%）**；RGB-D 三路一致仿真时间戳 **577 组**；Windows↔M6 报文 UTC 差中位数 **2 ms**。
  2. **Step 1（`M1 + M6`）**：
     - 话题隔离：`/cmd_vel_safe` 唯一发布者为 `m6_arbitrator`，仅由 Gazebo 差速底盘订阅；
     - **场景 A**：三段补扫后 `zone_A`（6.984 s，误差 `0.136 m`）与 `return_home`（20.641 s，误差 `0.139 m`）均 `SUCCEEDED (4)`；
     - **场景 B**：Gazebo 插入真实近障（前向最小距 `0.230 m`）→ M6 报 `NAVIGATING/L1`，将 Nav2 输入前向 `0.252 m/s` 精准截断为 **`0.000 m/s`**；
     - **场景 E**：运动中 GUI `estop` → Windows 观测锁定 **4 ms**、首零速 **6 ms**、Nav2 Cancel **10 ms**、`/odom` 刹停 **78 ms**、M6 停稳确认 **593 ms**；锁定期间 `resume` / `navigate_to` / `reset_estop(false)` **3/3（100%）拒绝**；显式复位成功回 `IDLE`；断心跳 **1110 ms** 精准触发 `heartbeat_timeout` 并复位恢复。
  3. **Step 2（`+ M3` 手势协议链）**：M3 单元测试 **11/11** 与 `replay.py` 通过；真实 `GestureFSM + GesturePublisher` 经 `ws://127.0.0.1:9090` 跑通 `Open_Palm`（锁 `ESTOP` 且 `Victory` 无法解锁）→ GUI 显式复位 → `Closed_Fist`（`PAUSED`）→ `Victory`（恢复位移）→ `Thumb_Down`（`RETURNING → IDLE`，误差 `0.139 m`）。
  4. **Step 3（`+ M5 --bridge` 离线规则兜底）**：`"去东侧A区"` 真实驱动抵达 A 区（误差 `0.134 m`）；`"去(99, 99)"` 拦截拒单（车静止）；L0 锁定期 `"去B区"` 与 `"解除急停"` **2/2 拒单**且保持锁定；`is_final=false` 中间句 3 s 内 **0 输出**。
- **结论、替代解释与局限**：
  - **可支持结论**：Gate 1 核心骨架（`M1 + M6 + M3协议链 + M5`）在真实 D3D12 仿真与跨端桥接下已稳定闭环，安全互锁与资源余量均达标。
  - **已知非阻塞项**：`slam.yaml`（`double 0.20`）与 `LaserScan.range_min`（`float32` `0.20000000298 m`）相差 `2.98×10⁻⁹ m`，SLAM Toolbox 启动时仍打印一条无害提示并自动采用传感器值（P2）；M6 并行冷启动若宿主机晚连 > 1 s 会进 `heartbeat_timeout`，显式复位一次即可恢复（P1）。
  - **局限性（未覆盖项）**：尚未完成 Tkinter 四宫格 GUI 桌面目视操作与真手摄像头 M3 验收（缺失 `C:\rescuebot_assets\models\gesture_recognizer.task`）；尚未接入 M2 机载视觉标注与 M4 流式语音/双对象询问（Gate 2）。
- **下一步行动**：
  - 将 `fix/m1-gate1-stability` 提 PR 合入 `main`；研究者补齐 `gesture_recognizer.task` 完成 5 分钟 GUI + 真手摄像头现场验收与截图；同步催促 M4 合入后启动 Gate 2 全链路联调（`+M2 → +M4`）。
