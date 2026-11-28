# M3 指挥官手势识别与三态迟滞状态机（个人任务书）

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 3 郭佳祺
- **Git 分支**：`feat/m3-gesture`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `host_app/m3_gesture/` 及个人实验目录 `experiments/m3_gesture/`。
- **运行环境（重要减负）**：**纯 Windows + Python 开发，严禁安装 WSL2、Ubuntu 或引入 `rclpy`！**
- **硬性路径与分辨率约束（ADR-002）**：
  - 摄像头分辨率**锁定 `640×480`**（`EXP-001` 实测降至 `320×240` 后手部检出率从 99% 降至 80%（下降 19 个百分点）且端到端几乎不省时）；
  - MediaPipe 模型权重**必须置于纯英文路径**（默认 `C:\rescuebot_assets\models\`，可通过 `$env:RESCUEBOT_ASSETS_DIR` 读取），规避 Windows 中文路径加载崩溃。

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../AGENTS.md) ｜ [COLLABORATION.md](../../COLLABORATION.md) ｜ [DECISIONS.md](../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../interfaces/CONTRACT.md) §2.1–2.4、§3.2、§4.2、§7
- 契约工具：[interfaces/validate_contract.py](../../interfaces/validate_contract.py) ｜ [interfaces/mock_publisher.py](../../interfaces/mock_publisher.py)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §2.6、§2.11、§2.12。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/03，全程独立无阻）
1. **双方法识别层（6 类固定词表）**：
   - 基于 MediaPipe Hands / Gesture Recognizer 在 `640×480` 实时画面识别 5 类静态手势 + 无手势：`Open_Palm`、`Closed_Fist`、`Thumb_Up`、`Victory`、`Thumb_Down`、`None`（全部命中 MediaPipe 原生词表）。
   - 同时实现一套基于 21 个手部关键点的**几何规则分类器**，用于 W15 消融对比实验。
2. **三态迟滞防抖状态机（`IDLE -> CANDIDATE -> ACTIVE`）**：
   - 连续满足高置信度与保持帧数进入 `ACTIVE` 时**仅发布 1 次**离散事件；跌破低阈值经冷却期复位，确保静止/无指令时零误触发。
   - **`Open_Palm`（L0 急停）独立短确认路径**：设置更短保持门槛，保证最快制动同时不误触。
3. **跨端 WebSocket 客户端与 `--dry-run` 模式**：
   - 使用 `websockets==15.0.1` 连接 `ws://127.0.0.1:9090`，**必须显式设置 `proxy=None, compression=None`**，向 `/hri/gesture_event` 发布 `std_msgs/msg/String`（`data` 为紧凑 UTF-8 JSON，`fsm_state="ACTIVE"`）。
   - 提供 `--dry-run` 命令行模式（无 rosbridge 时直接本地打印触发事件 JSON）与固定录制视频/序列回放测试。
4. **DoD 自检**：
   - 本地跑通摄像头 5 类手势稳定触发与静止零误触；
   - 对单条输出 JSON 运行 `python -X utf8 interfaces/validate_contract.py --topic /hri/gesture_event` 通过校验。

## 4. 关键阻塞点与上下游交接协议
- **11/30 – 12/03**：**完全无外部阻塞**，自己在 Windows 上可独立完成全部识别、状态机与本地延迟评测。
- **对外交付（12/03 周四晚前）**：提交 PR 合入 `main`，附本地 `640×480` 识别截图与单测通过日志，准备接入主力机。
- **阻塞点（12/04）**：需在主力机验证手势指令经 `rosbridge` 真实控制 Gazebo 机器人（尤其 L0 急停制动）。

## 5. Gate 1 / Gate 2 联调接入指南
- **Gate 1（12/04 – 12/06）**：在冯维翰的 RTX 5060 主力机 `git pull` 后，启动 M3 连接本机 `ws://127.0.0.1:9090`（接通已运行的 `M1 + M6`）：
  - 验证 **场景 E**：导航中比 `Open_Palm`（张掌）立刻锁 `ESTOP` 刹停；
  - 验证 **场景 C 的手势接管部分**：使用 `Closed_Fist`（暂停）、`Victory`（继续）、`Thumb_Down`（返航）平稳接管控制（高噪语音失效对照在 Gate 2 接入 M4 后完整验证）。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 对照报告 §2.11 与 §2.12 节目标（5 类+无手势宏平均 F1 ≥ 0.85、端到端单帧延迟 P95 < 100 ms），在 `experiments/m3_gesture/` 留存真实原始日志与图表：
  - **对比实验条件**：逐帧直出 vs. 多帧确认 vs. 三态迟滞状态机；不同视角与光照条件；几何规则分类器 vs. MediaPipe 预训练模型。
  - **必出指标与图表**：完整 **6×6 混淆矩阵**、宏平均 F1、无手势静止误触发率、事件响应与单帧端到端延迟 P50/P95。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：主闭环强绑定 4 类无歧义控制手势（`Open_Palm` 急停 / `Closed_Fist` 暂停 / `Victory` 继续 / `Thumb_Down` 返航）+ 三态迟滞状态机。
- **进阶止损（ADR-003）**：`Thumb_Up`（确认）作为高噪下替代语音确认的轻量扩展，不阻塞主闭环验收。
