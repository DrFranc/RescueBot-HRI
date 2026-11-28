# M6 多模态仲裁状态机、安全互锁与 rosbridge（个人任务书 · WSL2 侧）

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 6 谷青原（同步负责 `host_app/m6_gui/`）
- **Git 分支**：`feat/m6-arb-gui`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `ros2_ws/src/m6_arbitrator/`、`host_app/m6_gui/` 及个人实验目录 `experiments/m6_system/`。
- **运行环境**：WSL2 Ubuntu 22.04 + ROS 2 Humble（全节点 `use_sim_time:=true`，`ROS_DOMAIN_ID=41`、`ROS_LOCALHOST_ONLY=1`），搭配 `rosbridge_websocket`（`127.0.0.1:9090`）。

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../../AGENTS.md) ｜ [COLLABORATION.md](../../../COLLABORATION.md) ｜ [DECISIONS.md](../../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../../interfaces/CONTRACT.md) §2–5、§6 ｜ 共享区域文件：[interfaces/zones.json](../../../interfaces/zones.json)
- 契约工具：[interfaces/validate_contract.py](../../../interfaces/validate_contract.py) ｜ [interfaces/mock_publisher.py](../../../interfaces/mock_publisher.py)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §2.9、§2.11、§2.12。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/03，不依赖他人硬件/仿真）
1. **7 态确定性仲裁状态机与运行时过滤**：
   - 实现 `IDLE`、`EXPLORING`、`NAVIGATING`、`INTERACTING`、`PAUSED`、`RETURNING`、`ESTOP` 7 态跃迁，以 5 Hz 及每次状态切换即时发布 `/system/state`。
   - **唯一底盘速度入口**：订阅 `/cmd_vel_nav`，**唯一发布 `/cmd_vel_safe`（20–50 Hz）**；通过 `/navigate_to_pose` Action Client 下发与取消 Nav2 导航目标。
   - **运行时指令过滤**：收到 `/hri/task_cmd` 运动指令时，必须校验 `source_role == "commander"`、`validated == true` 且未过期（UTC Epoch 毫秒 `now_ms - ts_ms <= ttl_ms`），否则拒收。
2. **4 级安全优先级互锁（严格 `L0 > L1 > L2 > L3`）**：
   - **L0（最高急停）**：以下任一条件触发即绕过 M5 置 `ESTOP` + `estop_locked=true`，Cancel Nav2 目标并持续零速（**心跳与节点看门狗一律使用本地单调时钟计时，不受 Gazebo 暂停或 `/clock` 跳变影响**）：① M3 `Open_Palm`；② M4 **`source_role="commander"` 且 `is_final=true`** 的急停口令；③ GUI `estop`；④ **`client_id="host_bridge"` 心跳超时 `> 1000 ms`**；⑤ 关键节点异常 `node_fault`（`/scan` 或 `/odom` 超时 `> 1000 ms`，或 `/navigate_to_pose` 不可用）。
   - **L0 唯一复位条件**：仅当 `estop_locked == true` 且收到 `/hri/gui_cmd`（`cmd="reset_estop"`、`operator_confirm=true`）且 `can_reset_estop == true`（`host_bridge` 心跳恢复、无 `node_fault` 且雷达前向无障碍）时方可复位回 `IDLE`。
   - **L1（防撞）**：订阅 `/scan`，前向 $\pm 35^\circ$ 最小距离 `< 0.25 m` 时强制截断 `/cmd_vel_safe` 正向线速度。
   - **L2（人工干预）**：响应合法暂停/继续/返航/改派，抢占 L3 自主行为。
3. **双对象交互停稳触发、退出与遥测汇总**：
   - 收到 M2 `status="confirmed"`、`victim_audio_id != null`、`interaction_state="unvisited"` 目标时导航至安全观察位，确认 `/odom` **持续零速 ≥ 0.5 s** 满足 `robot_stopped=true` 后进入 `INTERACTING` 并发布 `/hri/victim_audio_req`（记录当前 `active_target_id` 与 `active_session_id`）。
   - **仅在同时满足以下 5 项条件**时按台账回包退出 `INTERACTING`：① 当前状态为 `INTERACTING`；② 收到 `/hri/task_cmd`（`action="update_victim_record"`、`source_role="victim_sim"`、`validated=true`）；③ `params.target_id == active_target_id` 且 **`trace_id == active_session_id`**；④ 未过期（UTC Epoch `now_ms - ts_ms <= ttl_ms`）；⑤ `params.interaction_state` 为终态（`"responded"` / `"no_response"`）。超过**本地单调时钟**保护超时 `timeout_ms + 5000 ms` 仍未匹配时亦安全退出，按任务队列恢复或回 `IDLE`。
   - 按 1 Hz 汇总发布 `/system/metrics`。
4. **DoD 自检**：`interfaces/mock_publisher.py --all` 对每个自定义业务 Topic **只发 1 次**，不覆盖 `/scan`、`/odom`、Nav2 Action 或连续 5 Hz 心跳超时；M6 须在 `m6_arbitrator` 内自建轻量测试桩/夹具注入模拟雷达/里程计/Nav2 响应与心跳断连（12/01 后可辅以 M1 `rosbag2`），验证 L0 锁定、不可被 `task_cmd` 解除、L1 截断及输出符合 `validate_contract.py`。

## 4. 关键阻塞点与上下游交接协议
- **12/02（周三晚）**：从 **M1 冯维翰** 接收实测 `interfaces/zones.json`。
- **12/04（周五）Gate 1 首棒联调 `M1 + M6`**：和 M1 冯维翰一起接通真实 `/scan`、`/odom`、`/cmd_vel_nav -> /cmd_vel_safe` 与 `/navigate_to_pose` Cancel，随后依次接收 **M3**（手势）、**M5**（文本任务）。
- **12/07（周一）Gate 2 全链路**：依次接入 **M2**（真实 `/hazard/detections` 触发 `INTERACTING`）与 **M4**（流式语音与被困音频闭环）。

## 5. Gate 1 / Gate 2 联调接入指南
- 主力机联调时先起 `rosbridge_websocket`（`address:=127.0.0.1 port:=9090`）与 `m6_arbitrator` 节点，观察 `/system/state` 与 `/system/metrics` 心跳稳定后再逐个启动宿主机模块。
- 重点验证 **场景 B**（L1 避障截断）、**场景 D**（停稳触发 `/hri/victim_audio_req`）、**场景 E**（张掌/GUI/断连 L0 急停锁定与唯一人工复位）。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 对照报告 §2.11 与 §2.12 节目标（L0 急停锁定/复位 **100% 通过**、仲裁器急停响应 **< 50 ms**、满载 RTF ≥ 0.7），在 `experiments/m6_system/` 保存真实日志与图表：
  - **对比实验条件**：4 级多模态冲突注入测试；跨端心跳断连注入测试；算力/内存优化措施（`.wslconfig` 限额、VAD 门控、降频/ONNX）开启前后的 **端到端时延瀑布图** 与 **RAM / CPU / RTF 实测对照表**。
  - **计时口径明确**：仲裁器内部急停响应（**< 50 ms**）指节点收到 L0 触发事件至发出零速 `/cmd_vel_safe` 并发送 Nav2 Cancel 的耗时，与 GUI 端测量的端到端制动时间（点击/触发至 `/odom` 归零）共同组成时延瀑布图。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：7 态确定性状态机、4 级安全互锁（L0 100% 可靠）、跨端 `rosbridge` 与心跳监测、`/system/metrics` 记录。
- **进阶止损（ADR-002 & 报告 §3.3）**：若 W15 满载宿主机 RAM **持续 > 92%** 或 Gazebo 原生 **RTF < 0.7**，协调按顺序执行：① 检查 `.wslconfig` 限额（6–8 GB）与 M4 严格 VAD 门控 → ② 评估 FunASR/YOLO 迁至 ONNX Runtime → ③ 若 RAM 仍持续 > 92% 将本地 TTS 切至云端流式接口。
