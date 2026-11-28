# M6 四宫格指挥 GUI 与跨端心跳守护（个人任务书 · Windows 侧）

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 6 谷青原（同步负责 `ros2_ws/src/m6_arbitrator/`）
- **Git 分支**：`feat/m6-arb-gui`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `host_app/m6_gui/`、`ros2_ws/src/m6_arbitrator/` 及个人实验目录 `experiments/m6_system/`。
- **运行环境**：Windows 11 Python / 轻量 Web 桌面面板（通过 `websockets==15.0.1` 连接 `ws://127.0.0.1:9090`，**必须显式设置 `proxy=None, compression=None`**）。

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../AGENTS.md) ｜ [COLLABORATION.md](../../COLLABORATION.md) ｜ [DECISIONS.md](../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../interfaces/CONTRACT.md) §2.1–2.2、§3.2、§4.7–4.10、§7
- 契约工具：[interfaces/validate_contract.py](../../interfaces/validate_contract.py) ｜ [interfaces/mock_publisher.py](../../interfaces/mock_publisher.py)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §1.7、§2.9、§2.11。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/03，不依赖他人）
1. **宿主机 5 Hz 心跳守护**：
   - 由宿主机守护线程以 **5 Hz（每 200 ms）**固定使用 **`client_id="host_bridge"`** 向 `/system/heartbeat` 发布心跳，作为仲裁器检测跨端断连（> 1000 ms 锁 L0）的唯一心跳源。
2. **四宫格指挥软件原型布局（对齐报告 §1.7 节）**：
   - **左上（实时灾情地图主区）**：渲染 `/map` 占据栅格、`/robot_pose` 轨迹与 `/hazard/detections` 语义标记（`V01`/`H01`/“待核查”），点击可看坐标、置信度、图像证据与交互状态（开发期保留 RViz 作为可视化保底）。
   - **右上（实时机器人视角）**：显示 `/camera/image_raw` 画面（或叠加检测信息）及当前 `/system/state` 状态标牌。
   - **左下（交互与任务日志）**：实时滚动展示 `/hri/asr_text`（指挥官临时/最终字幕与模拟被困人员回应）、`/hri/task_cmd` 的 `reply_text` 与 `sop_citations`、以及系统状态跃迁记录。
   - **右下（控制面板、灾情列表与遥测）**：提供 `开始巡检 / 暂停 / 继续 / 返航 / 急停(L0) / 人工复位急停` 按钮、灾情台账（同时订阅 `/hazard/detections` 与 `validated=true` 的 `/hri/task_cmd(action="update_victim_record")`，按 `string[]` 读取 `params.clues` 并同步更新对应 `params.target_id` 的 `interaction_state`）与人工确认（`confirm_target`），以及 `/system/metrics` 实时遥测（RTF、桥接延迟、RAM/CPU）。
3. **对齐 `validate_contract.py` 控制指令硬规则**：
   - 发布 `/hri/gui_cmd` 时，`cmd="reset_estop"` 必须弹出二次人工确认并将 `operator_confirm` 置为 `true`（仅当 `/system/state` 的 `can_reset_estop=true` 时允许点击高亮）；
   - `confirm_target` 必须在 `params` 中携带 `target_id` 与 `human_verified`（boolean）。
4. **DoD 自检**：`interfaces/mock_publisher.py --all` 对每个自定义业务 Topic **仅发 1 条**，不涵盖 `/map`、`/camera/image_raw` 或连续 5 Hz 心跳/断连测试；GUI 独立自测须使用模块内轻量合成相机/地图与连续心跳测试桩（或 12/01 后回放 M1 `rosbag2`），验证四宫格刷新无卡死，且 `/hri/gui_cmd` 与 `/system/heartbeat` 通过 `validate_contract.py` 校验。

## 4. 关键阻塞点与上下游交接协议
- **与仲裁器同步联调（12/04 Gate 1）**：先与 `m6_arbitrator` + `m1_sim_nav` 跑通急停按钮、人工复位确认、心跳断开自动触发 L0、地图与相机流显示。
- **12/07 – 12/09 Gate 2**：完整接入 M2 语义标牌/证据图点击预览、M4 实时字幕流与 M5 SOP 引用显示，并负责将 `/system/metrics` 落盘为 JSONL/CSV 日志文件供全组 W15 分析。

## 5. Gate 1 / Gate 2 联调接入指南
- 建议将四宫格 GUI 的图像订阅做适度节流（如界面刷新 10–15 Hz），避免跨端传输大分辨率图像拖垮宿主机 CPU/RAM；急停与复位按钮必须保持独立高优先级无阻塞响应。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 结合 `m6_arbitrator` 产出的 `/system/metrics` 实测日志，在 `experiments/m6_system/` 导出端到端延迟瀑布图、**端到端急停制动时间（GUI 点击至 `/odom` 归零，与仲裁器内部 `< 50 ms` 响应口径共同呈现）**、以及降载优化前后宿主机 RAM/CPU/RTF 对比图，作为 M6 个人期末报告核心实测数据。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：四宫格核心状态与控制按钮可用、5 Hz 心跳守护、灾情列表与遥测显示、RViz 可视化保底。
- **进阶止损（§1.4）**：报告一键自动导出、复杂交互式地图拖拽点选或炫酷动效均为进阶项，不得占用核心联调与稳定性测试时间。
