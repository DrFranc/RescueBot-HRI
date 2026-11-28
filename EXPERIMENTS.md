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
