# RescueBot-HRI 统一接口契约（CONTRACT）

> - **版本**：`v1.0-draft`（第 13 周末启动会全员确认后升为 `v1.0-frozen`）
> - **维护责任人**：M1 冯维翰（组长 / 仿真与导航）& M6 谷青原（多模态仲裁、跨端桥接与指挥 GUI）
> - **适用范围**：M1（废墟仿真/SLAM/Nav2）、M2（机载视觉/RGB-D反投影/语义地图）、M3（手势识别）、M4（流式语音/TTS）、M5（任务大脑/SOP RAG/双对象会话）、M6（仲裁状态机/安全互锁/桥接/GUI）
> - **参考依据**：`PROJECT_BRIEF.md`、`DECISIONS.md`（ADR-001/002/003）、`docs/01_产品设计技术方案与研发计划报告.md`（2.4–2.10 节）及 `probes/exp001/` 基线实测

---

## 一、契约冻结与变更铁律

1. **契约先行（Contract-First）**：第 14 周周一～周四各模块完全独立并行开发，**任何节点不得私自发明未写入本文件的 Topic、Action 或 JSON 字段**。
2. **实现唯一准绳（覆盖早期报告简写）**：若 `docs/01_产品设计技术方案与研发计划报告.md` §2.10 的概览表存在字段简写（如 `params_json`、`/camera/depth` 或将 ASR/TTS 合并为一行），**所有工程实现一律以本文件及 `interfaces/validate_contract.py` 为准**（即 `params` 为 JSON 对象、深度话题为 `/camera/depth/image_raw`、ASR 与 TTS 为两套独立 Schema）。
3. **冻结后变更流程**：`v1.0-frozen` 冻结后，如需修改 Topic 名称、JSON 字段名、枚举值、坐标系或默认参数：
   - 必须先提交修改本文件 `interfaces/CONTRACT.md` 的 Pull Request（PR）；
   - 在项目群 `@所有人` 说明变更原因与影响方；
   - 经 **M1（冯维翰）与 M6（谷青原）共同确认**并合并后，各模块方可同步修改代码。
4. **Mock 对齐原则**：单模块单元测试使用的 Mock 数据必须严格遵循第 4 节给出的 JSON Schema 与第 6 节的 `zones.json` 格式。

---

## 二、全局环境与跨端传输规范（基于 `EXP-001` 实测固化）

### 2.1 环境变量与跨端渲染
- **ROS 2 中间件统一配置（WSL2 侧）**：
  - 发行版：Ubuntu 22.04 + ROS 2 Humble + Gazebo 11
  - `ROS_DOMAIN_ID=41`
  - `ROS_LOCALHOST_ONLY=1`
- **主力机 GPU 渲染环境变量（WSL2 启动 Gazebo 必须强制声明）**：
  - `GALLIUM_DRIVER=d3d12`
  - `MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA`
- **跨端桥接服务（WSL2 → Windows 宿主机）**：
  - `rosbridge_websocket` 固定监听：`ws://127.0.0.1:9090`
  - Windows 宿主机 Python 客户端（基于 `websockets`）建立连接时**必须显式设置 `proxy=None, compression=None`**（沿用 `probes/exp001/bridge.py` 实测参数，避免代理劫持或压缩协商异常）。

### 2.2 消息分层铁律（Windows 侧零 ROS 2 依赖）
- **标准机器人传感 / 导航 / TF 话题**：使用标准 ROS 2 原生消息类型（`sensor_msgs`、`nav_msgs`、`geometry_msgs`、`nav2_msgs`、`tf2_msgs`、`rosgraph_msgs`）。
- **全部自定义业务话题（`/hazard/*`、`/hri/*`、`/system/*`）**：统一使用 **`std_msgs/msg/String`**，其 `data` 字段承载紧凑 UTF-8 JSON 字符串：
  ```python
  json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
  ```
  *设计目的*：Windows 宿主机（M3、M4、M5、M6-GUI）无需安装 WSL2 或编译自定义 ROS 2 `.msg` 接口包，通过 `rosbridge_websocket` 即可直接收发全部业务消息。

### 2.3 时间同步、三套时钟口径与坐标系
- **三套时钟严格分工**（避免 Gazebo 暂停或 `rosbag2` 回放跳时影响安全看门狗）：
  1. **仿真感知与导航时钟（ROS `/clock`，`use_sim_time:=true`）**：WSL2 内全部 ROS 2 节点必须开启 `use_sim_time:=true`，用于 TF2 对齐、SLAM、Nav2、RGB-D 时间戳同步与 `rosbag2` 回放。
  2. **安全看门狗与保护超时时钟（本地单调时钟 `time.monotonic()` / ROS `STEADY_TIME`）**：M6 对 `host_bridge` 心跳超时（`> 1000 ms`）、`node_fault`（`/scan` 或 `/odom` 超时 `> 1000 ms`）以及 `INTERACTING` 保护退出超时（`timeout_ms + 5000 ms`）的计时**一律使用本地单调时钟**，不受 Gazebo 暂停或回放跳时影响。
  3. **跨端事件时间戳与任务 TTL 时钟（UTC Epoch 毫秒）**：所有自定义业务 JSON 必须包含：
     - `schema_version` (`string`)：固定 `"1.0"`
     - `ts_ms` (`integer`)：发送端采样/生成的 UTC Epoch 毫秒整数（`int(time.time() * 1000)`）；M6 判定任务过期（`now_ms - ts_ms > ttl_ms`）时 `now_ms` 同样取 UTC Epoch 毫秒。
- **统一坐标系链与单位**：
  - TF2 变换链：`map → odom → base_link → {base_scan, camera_link, camera_optical_frame}`
  - 长度单位：米（`m`）；航向角 `yaw` 单位：弧度（`rad`，右手坐标系，逆时针为正）。
  - 坐标映射规则：M2 像素反投影必须通过对应时间戳（或安全容差内最近邻）的 `TF2(map ← camera_optical_frame)` 变换至 `map` 系；TF 缺失或深度无效时严禁写入虚假坐标。

### 2.4 纯 ASCII 资产路径规范（Windows 与 WSL2 跨端映射）
- `EXP-001` 已验证 Windows 中文路径会导致 MediaPipe 模型加载失败。
- 所有本地模型权重、模拟被困人员预录音频、RAG 知识库索引及视觉证据图**统一存放于纯英文路径**：
  - **Windows 宿主机（M3/M4/M5/M6-GUI）**：通过 `$env:RESCUEBOT_ASSETS_DIR` 指定，默认 `C:\rescuebot_assets`；
  - **WSL2 ROS 2 节点（M1/M2/M6-仲裁器）**：通过 `export RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets` 读写同一共享物理目录。
- 统一子目录结构：
  - `<ASSETS_DIR>/models/`（MediaPipe `.task`、FunASR、YOLO/ONNX 权重）
  - `<ASSETS_DIR>/bags/`（M1 录制交付给 M2/M6 的 `rosbag2` 离线测试包）
  - `<ASSETS_DIR>/victim_audio/`（与目标 ID 绑定的预录回应音频，如 `V01.wav`）
  - `<ASSETS_DIR>/evidence/`（M2 保存的目标图像证据，如 `V01_20261207_143012.jpg`）
  - `<ASSETS_DIR>/sop_kb/`（M5 民用应急 SOP 文档与向量索引）

---

## 三、全系统 Topic / Action 总览表

### 3.1 标准 ROS 2 通道（WSL2 内核及桥接读取）

| Topic / Action 名称 | ROS 2 类型 | 发布方 → 订阅方 | QoS / 频率要求 | 核心约束说明 |
|---|---|---|---|---|
| `/clock` | `rosgraph_msgs/msg/Clock` | Gazebo → WSL2 全节点 | Gazebo 仿真步进 | 全 WSL2 节点必须 `use_sim_time:=true` |
| `/tf`, `/tf_static` | `tf2_msgs/msg/TFMessage` | Gazebo, M1 → M1, M2, M6 | `tf_static` 为 `TransientLocal` | 维持 `map→odom→base_link→sensor` 完整链 |
| `/scan` | `sensor_msgs/msg/LaserScan` | Gazebo/M1 → M1, M6 | `SensorData` (`BestEffort`) | M6 订阅用于 L1 前向最近障碍物防撞检查 |
| `/odom` | `nav_msgs/msg/Odometry` | Gazebo/M1 → M1, M6 | `SensorData` (`BestEffort`) | M6 用于判断 `robot_stopped`（线/角速度近零） |
| `/map` | `nav_msgs/msg/OccupancyGrid` | M1 (SLAM Toolbox) → M2, M5, M6 | `TransientLocal`, `Reliable` | 全局 2D 占据栅格地图 |
| `/robot_pose` | `geometry_msgs/msg/PoseStamped` | M1 → M2, M5, M6 | `Reliable`, 10 Hz | M1 基于 `map→base_link` TF 发布，便于桥接与 GUI 读取 |
| `/camera/image_raw` | `sensor_msgs/msg/Image` | Gazebo/M1 → M2, M6(GUI) | `BestEffort, depth=1` | 丢弃陈旧帧防积压；若 Gazebo 默认名不同须由 M1 remap |
| `/camera/depth/image_raw` | `sensor_msgs/msg/Image` | Gazebo/M1 → M2 | `BestEffort, depth=1` | 与 RGB 对齐，用于像素反投影求深度 $Z$ |
| `/camera/camera_info` | `sensor_msgs/msg/CameraInfo` | Gazebo/M1 → M2 | `BestEffort, depth=1` | 提供内参 $(f_x, f_y, c_x, c_y)$ |
| `/navigate_to_pose` | `nav2_msgs/action/NavigateToPose` | M6(Client) ↔ M1(Nav2) | ROS 2 Action | 唯一 Nav2 导航任务入口；L0 急停时由 M6 立即发 Cancel |
| `/cmd_vel_nav` | `geometry_msgs/msg/Twist` | M1(Nav2) → M6 | `Reliable` / 20 Hz | **Nav2 输出必须重映射到此话题，严禁直连底盘** |
| `/cmd_vel_safe` | `geometry_msgs/msg/Twist` | **M6 → Gazebo 底盘** | `Reliable` / 20–50 Hz | **系统唯一底盘速度入口**，任何其他模块严禁发布 |

### 3.2 自定义 JSON 业务通道（统一 `std_msgs/msg/String`）

| Topic 名称 | ROS 2 类型 | 发布方 → 订阅方 | 频率 / 触发方式 | 所属职责边界 |
|---|---|---|---|---|
| `/hazard/detections` | `std_msgs/msg/String` | M2 → M5, M6 | 5–10 Hz 或目标更新推送 | 目标检测、RGB-D 反投影坐标与“待核查”标注 |
| `/hri/gesture_event` | `std_msgs/msg/String` | M3 → M6 | 离散触发（三态迟滞） | 仅在进入 `ACTIVE` 或急停短路径确认时发 1 次 |
| `/hri/asr_text` | `std_msgs/msg/String` | M4 → M5, M6 | 流式中间态 + 最终句 | `is_final=false` 仅展示；`victim_sim` 严禁控车 |
| `/hri/tts_text` | `std_msgs/msg/String` | M5, M6 → M4 | 按需事件触发 | 播报给指挥官或向模拟被困人员发声，支持取消 |
| `/hri/victim_audio_req` | `std_msgs/msg/String` | M6 → M4 | 进入 `INTERACTING` 时触发 | 触发询问播报并读取绑定模拟被困人员预录音频 |
| `/hri/task_cmd` | `std_msgs/msg/String` | M5 → M6 | 按需事件触发 | 经 LLM+双层校验的高层任务指令，严禁直控速度 |
| `/hri/gui_cmd` | `std_msgs/msg/String` | M6(GUI) → M6(仲裁器) | 人工点击触发 | 急停、显式复位急停、暂停/继续/返航、人工确认目标 |
| `/system/heartbeat` | `std_msgs/msg/String` | 宿主机端 → M6 | 5 Hz（每 200 ms） | 断连或超时 > 1000 ms 触发 L0 `ESTOP` |
| `/system/state` | `std_msgs/msg/String` | M6 → 全员 / GUI / M5 | 5 Hz + 跃迁立即发布 | 发布 7 态状态机、安全级别与当前绑定目标 |
| `/system/metrics` | `std_msgs/msg/String` | M6 → GUI / 日志记录 | 1 Hz | 汇总 RTF、桥接延迟、RAM/CPU 与各模块帧率健康度 |

---

## 四、自定义 JSON 通道详细 Schema 与标准示例

> 以下所有 JSON 示例均为严格合法 JSON（无注释），可直接用于单模块单元测试与 Mock 脚本。

### 4.1 `/hazard/detections`（M2 → M5, M6）

M2 对检测结果完成 RGB-D 反投影、TF2 坐标变换及空间多帧去重后发布。**当深度无效（`NaN`/`Inf`/超出量程）、TF 缺失或置信度低于阈值时，必须设 `status="needs_review"` 且不发布虚假坐标（`map_xy=null`）。**

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `event_id` | string | 是 | UUID 或唯一事件 ID |
| `target_id` | string | 是 | 全局唯一目标编号：疑似人员/伤员 `V01`、`V02`…；危险源 `H01`、`H02`…；未归类 `U01`… |
| `class_id` | string | 是 | 枚举：`victim_marker` / `victim_person` / `hazard_fire` / `hazard_chemical` / `hazard_collapse` / `unknown` |
| `status` | string | 是 | 枚举：`confirmed` / `needs_review` |
| `review_reason` | string \| null | 是 | `confirmed` 时为 `null`；否则枚举：`invalid_depth` / `tf_missing` / `low_confidence` |
| `map_xy` | number[2] \| null | 是 | `[x, y]`（`map` 系坐标，单位 `m`）；无法可靠反投影时必须为 `null` |
| `score` | number | 是 | 检测置信度 `[0.0, 1.0]` |
| `pose_cue` | string | 是 | 枚举：`standing` / `crouching` / `fallen` / `unknown`（**仅外观姿态线索，严禁推断伤情或生命体征**） |
| `evidence_path` | string | 是 | 图像证据文件路径（位于纯 ASCII 路径下）或相对路径 |
| `victim_audio_id` | string \| null | 是 | 绑定模拟被困人员音频 ID（如 `"V01"`）；非人员目标为 `null` |
| `interaction_state` | string | 是 | 枚举：`unvisited` / `interacting` / `responded` / `no_response` |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "event_id": "det-20261205-0014",
  "target_id": "V01",
  "class_id": "victim_marker",
  "status": "confirmed",
  "review_reason": null,
  "map_xy": [3.42, -1.18],
  "score": 0.94,
  "pose_cue": "fallen",
  "evidence_path": "C:/rescuebot_assets/evidence/V01_0014.jpg",
  "victim_audio_id": "V01",
  "interaction_state": "unvisited",
  "ts_ms": 1764912000123
}
```

---

### 4.2 `/hri/gesture_event`（M3 → M6）

严格遵循 `ADR-003` 的**识别层与控制绑定解耦**约定：
- **M3 识别层输出词表**（全部命中 MediaPipe 原生预训练词表）：`Open_Palm`、`Closed_Fist`、`Thumb_Up`、`Victory`、`Thumb_Down`、`None`。
- **M6 控制绑定映射**（本主题默认主闭环强绑定 4 类无歧义动作）：
  - `Open_Palm` → **L0 急停锁定**（M3 走独立短确认路径，立即发布）
  - `Closed_Fist` → **暂停（`PAUSED`）**
  - `Victory` → **继续/恢复**
  - `Thumb_Down` → **返航（`RETURNING`）**
  - `Thumb_Up` → **轻量确认 / 进阶扩展**（高噪环境下替代语音确认；无待确认上下文时 M6 可忽略）
  - `None` → 仅用于 M3 离线/在线评测统计，**一般不向 `/hri/gesture_event` 刷屏发送**

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `event_id` | string | 是 | 唯一事件 ID，供 M6 幂等去重 |
| `gesture` | string | 是 | 枚举：`Open_Palm` / `Closed_Fist` / `Thumb_Up` / `Victory` / `Thumb_Down` / `None` |
| `confidence` | number | 是 | MediaPipe 分类置信度 `[0.0, 1.0]` |
| `fsm_state` | string | 是 | 触发态固定 `"ACTIVE"`（三态迟滞：`IDLE` → `CANDIDATE` → `ACTIVE`） |
| `hold_ms` | integer | 是 | 本次连续稳定保持时长（ms） |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "event_id": "gest-0042",
  "gesture": "Open_Palm",
  "confidence": 0.96,
  "fsm_state": "ACTIVE",
  "hold_ms": 120,
  "ts_ms": 1764912015400
}
```

---

### 4.3 `/hri/asr_text`（M4 → M5, M6）

M4 通过 `session_id` 与 `source_role` 严格区分双对象输入，复用同一套 `fsmn-vad + SenseVoiceSmall` 推理会话。
- **硬性安全规则 1**：`is_final=false` 为流式中间字幕，**仅允许 GUI 展示，严禁触发 M5 工具调用或 M6 运动控制**。
- **硬性安全规则 2**：`source_role="victim_sim"` 的识别结果**仅允许 M5 更新目标台账记录，严禁触发任何导航/运动控制或推断生命体征**。
- **语音急停快捷路径**：当 `source_role="commander"` 且 `is_final=true` 识别出预设急停口令（如“急停”“紧急停止”），M6 可直接旁路 LLM 触发 L0 `ESTOP`。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `session_id` | string | 是 | 会话唯一 ID（指挥官会话与被困人员单目标询问独立） |
| `source_role` | string | 是 | 枚举：`commander` / `victim_sim` |
| `target_id` | string \| null | 是 | `commander` 时为 `null`；`victim_sim` 时必须为对应目标 ID（如 `"V01"`） |
| `text` | string | 是 | 识别文本；超时无回应时为空字符串 `""` |
| `confidence` | number | 是 | 识别或音频置信度 `[0.0, 1.0]` |
| `is_final` | boolean | 是 | `true` 表示 VAD 判停后的最终句；`false` 表示中间流式文本 |
| `is_barge_in` | boolean | 是 | 是否在 TTS 播报期间触发的指挥官语音打断 |
| `audio_status` | string | 是 | 枚举：`ok` / `timeout_no_response` / `low_snr_rejected` |
| `snr_db` | number \| null | 否 | 估计信噪比（dB），无法估计时为 `null` |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "session_id": "cmd-20261205-01",
  "source_role": "commander",
  "target_id": null,
  "text": "巡检东侧A区，发现人员后汇报，完成后返航",
  "confidence": 0.91,
  "is_final": true,
  "is_barge_in": false,
  "audio_status": "ok",
  "snr_db": 18.5,
  "ts_ms": 1764912020850
}
```

---

### 4.4 `/hri/tts_text`（M5, M6 → M4）

由 M5（任务反馈、追问、SOP 建议）或 M6（状态播报、急停提示）发往 M4 分句流式播报，支持立即打断当前播报或纯清空队列。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `session_id` | string | 是 | 对应会话 ID |
| `target_role` | string | 是 | 枚举：`commander` / `victim_sim` |
| `text` | string | 是 | 待播报文本；`cancel_only=true` 时可为 `""` |
| `priority` | string | 是 | 枚举：`normal` / `alert` / `estop` |
| `interrupt_current` | boolean | 是 | `true` 时立即停止当前正在播放的语音并清空旧队列 |
| `cancel_only` | boolean | 是 | `true` 时仅停止播放并清队列，不播报新文本 |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "session_id": "cmd-20261205-01",
  "target_role": "commander",
  "text": "已在A区发现目标V01，正在停稳并发起主动询问。",
  "priority": "alert",
  "interrupt_current": true,
  "cancel_only": false,
  "ts_ms": 1764912045100
}
```

---

### 4.5 `/hri/victim_audio_req`（M6 → M4）

当 M2 发现待交互人员目标（如 `V01`）且 M6 确认机器人进入 `INTERACTING` 停稳状态后，由 M6 发布本消息通知 M4：先播报主动询问语，随后读取与 `target_id` 绑定的模拟被困人员预录音频送入 ASR 并通过 `/hri/asr_text`（`source_role="victim_sim"`）回传。

- **会话回传**：M4 发布本次询问的每条 `/hri/asr_text` 时，必须原样复制请求中的 `session_id` 和 `target_id`。正常回复（`ok`）、低信噪比拒绝（`low_snr_rejected`）和超时（`timeout_no_response`）均须发布 `is_final=true` 的结束报文。超时的 `text` 为 `""`。
- **台账关联**：M5 处理该结束报文时，将 `/hri/asr_text.session_id` 写入 `/hri/task_cmd.trace_id`，将 `target_id` 写入 `params.target_id`，供 M6 按 §5.2 匹配本次询问。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `session_id` | string | 是 | 本次被困人员交互专属会话 ID（如 `"vic-V01-01"`） |
| `target_id` | string | 是 | 目标编号，如 `"V01"` |
| `inquiry_text` | string | 是 | 机器人主动播报的询问文本 |
| `timeout_ms` | integer | 是 | 等待/读取回应超时时长（ms），默认 `8000` |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "session_id": "vic-V01-01",
  "target_id": "V01",
  "inquiry_text": "这里是救援探测机器人，请问您能听到吗？需要什么帮助，周围环境是否安全？",
  "timeout_ms": 8000,
  "ts_ms": 1764912046000
}
```

---

### 4.6 `/hri/task_cmd`（M5 → M6）

M5 将指挥官自然语言（或被困人员回传解析）经云端 LLM Tool Calling + **双层强校验（Schema 校验 + 业务/地图边界校验）**后发布给 M6 执行。
- **硬性安全规则**：M5 严禁发布 `/cmd_vel_safe`，且 `action` 不允许用于解除 L0 `ESTOP`（L0 仅允许 GUI 人工显式复位）。
- **运行时过滤规则**：`validate_contract.py` 允许 `validated=false` 用于记录被拒或查询类报文，但 **M6 仲裁器在运行时必须拒绝执行任何 `validated == false` 或已过期（`now_ms - ts_ms > ttl_ms`）的运动控制指令**。
- **`goal_xy` 与双对象台账回传约束**：
  - `params.goal_xy` 必须为 2 维 `[x, y]` 或 3 维 `[x, y, yaw]` 有限数值数组（且落在 `zones.json` `bounds_xy` 内）；
  - **`source_role` 与 `action` 强绑定**：`action="update_victim_record"` 时 `source_role` **必须为 `"victim_sim"`**（严禁触发任何运动），`trace_id` **必须回传本次 `/hri/victim_audio_req` 的 `session_id`**（用于防旧回包串台），`params.target_id` 必须为非空字符串，`params.clues` 必须为字符串数组（`string[]`，无有效线索时为 `[]`），`params.interaction_state` 仅允许终态 `"responded"` 或 `"no_response"`；其余所有动作 `source_role` **必须为 `"commander"`**。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `task_id` | string | 是 | 全局唯一任务 ID |
| `trace_id` | string | 是 | 指挥官指令填指挥会话追踪 ID；`update_victim_record` **必须回传本次 `/hri/victim_audio_req` 的 `session_id`** |
| `source_role` | string | 是 | 枚举：`commander`（指挥官任务/查询/拒绝）/ `victim_sim`（**仅限 `action="update_victim_record"`**） |
| `action` | string | 是 | 枚举：`navigate_to` / `start_patrol` / `pause` / `resume` / `return_home` / `query_status` / `query_sop` / `update_victim_record` / `reject` |
| `params` | object | 是 | 各动作参数对象（`navigate_to` 含 `zone_id` 或 `goal_xy`；`start_patrol` 含 `zones` 列表；`update_victim_record` 必含非空 `target_id`、`clues` (`string[]`)、`interaction_state` (`responded` / `no_response`)） |
| `validated` | boolean | 是 | 是否通过双层强校验；M6 运行时拒绝执行 `validated=false` 的运动指令，GUI 仅按 `validated=true` 的台账回传更新状态 |
| `ttl_ms` | integer | 是 | 指令有效期（ms，建议 `10000`），M6 按 UTC Epoch 毫秒拒收过期指令 |
| `reply_text` | string | 是 | 同步给 GUI/日志的助手回复文本 |
| `sop_citations` | string[] | 是 | 命中的民用应急 SOP 出处列表，无则 `[]` |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "task_id": "task-20261205-008",
  "trace_id": "cmd-20261205-01",
  "source_role": "commander",
  "action": "start_patrol",
  "params": {
    "zones": ["zone_A", "zone_B"],
    "return_after": true,
    "goal_xy": [3.5, 1.2, 0.0]
  },
  "validated": true,
  "ttl_ms": 10000,
  "reply_text": "已校验任务：依次巡检A区、B区，发现目标后汇报，完成后自动返航。",
  "sop_citations": ["民用建筑坍塌应急搜救指南-第3.2节"],
  "ts_ms": 1764912021450
}
```

```json
{
  "schema_version": "1.0",
  "task_id": "task-20261205-009",
  "trace_id": "vic-V01-01",
  "source_role": "victim_sim",
  "action": "update_victim_record",
  "params": {
    "target_id": "V01",
    "clues": ["听到呼救回应", "左腿被轻物压住，请求协助"],
    "interaction_state": "responded"
  },
  "validated": true,
  "ttl_ms": 10000,
  "reply_text": "目标V01已回传求助线索，已更新语义台账（待人工核查）。",
  "sop_citations": ["民用建筑坍塌应急搜救指南-第4.1节"],
  "ts_ms": 1764912049200
}
```

---

### 4.7 `/hri/gui_cmd`（M6 GUI → M6 仲裁器）

指挥软件四宫格控制面板发往 WSL2 中央仲裁节点的确定性控制指令。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `event_id` | string | 是 | 唯一事件 ID |
| `cmd` | string | 是 | 枚举：`estop` / `reset_estop` / `pause` / `resume` / `return_home` / `start_patrol` / `confirm_target` / `navigate_to` |
| `params` | object | 是 | 附加参数（如 `confirm_target` 含 `{"target_id":"V01","human_verified":true}`；无参传 `{}`） |
| `operator_confirm` | boolean | 是 | **`cmd="reset_estop"` 时必须为 `true`**，否则仲裁器拒绝复位 |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "event_id": "gui-0019",
  "cmd": "reset_estop",
  "params": {},
  "operator_confirm": true,
  "ts_ms": 1764912100500
}
```

---

### 4.8 `/system/heartbeat`（宿主机端 → M6）

宿主机端桥接守护进程以 **5 Hz**（每 200 ms）发布心跳。**M6 仲裁器以 `client_id="host_bridge"` 连续超过 1000 ms 未收到有效心跳作为触发 L0 `ESTOP` 的唯一心跳判据**；其余枚举值（`m3_gesture` / `m4_speech` / `m5_brain` / `m6_gui`）可选发送，仅用于 `/system/metrics.node_health` 在线状态观测，不直接触发 L0 断连急停。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `client_id` | string | 是 | 枚举：`host_bridge` / `m3_gesture` / `m4_speech` / `m5_brain` / `m6_gui` |
| `seq` | integer | 是 | 单调递增序号 |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "client_id": "host_bridge",
  "seq": 1024,
  "ts_ms": 1764912105200
}
```

---

### 4.9 `/system/state`（M6 → 全员 / GUI / M5）

M6 作为系统唯一状态权威，以 5 Hz 周期及每次状态跃迁即时发布。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `state` | string | 是 | 7 态枚举：`IDLE` / `EXPLORING` / `NAVIGATING` / `INTERACTING` / `PAUSED` / `RETURNING` / `ESTOP` |
| `prev_state` | string | 是 | 上一状态（同 7 态枚举） |
| `safety_level` | string | 是 | 当前生效互锁等级：`L0` / `L1` / `L2` / `L3` / `NONE` |
| `estop_locked` | boolean | 是 | L0 急停是否处于锁定态 |
| `estop_reason` | string \| null | 是 | 锁定原因（如 `"gesture_open_palm"` / `"gui_estop"` / `"voice_estop"` / `"heartbeat_timeout"` / `null`） |
| `can_reset_estop` | boolean | 是 | 当前是否满足安全复位条件（如激光雷达前向距离安全、桥接心跳正常） |
| `min_lidar_dist_m` | number \| null | 是 | 当前前向扇区最小激光距离（m） |
| `active_task_id` | string \| null | 是 | 当前正在执行的任务 ID |
| `active_target_id` | string \| null | 是 | `INTERACTING` 状态下当前正在询问的目标 ID |
| `robot_stopped` | boolean | 是 | 机器人底盘线速度与角速度是否均已归零 |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "state": "INTERACTING",
  "prev_state": "NAVIGATING",
  "safety_level": "L3",
  "estop_locked": false,
  "estop_reason": null,
  "can_reset_estop": false,
  "min_lidar_dist_m": 1.42,
  "active_task_id": "task-20261205-008",
  "active_target_id": "V01",
  "robot_stopped": true,
  "ts_ms": 1764912045900
}
```

---

### 4.10 `/system/metrics`（M6 → GUI / 实验日志）

用于实时遥测看板及第 15 周算力/内存/延迟对照实验（1 Hz）。

| 字段 | 类型 | 必填 | 取值 / 约束说明 |
|---|---|---|---|
| `schema_version` | string | 是 | `"1.0"` |
| `gazebo_rtf` | number \| null | 是 | Gazebo 实时因子（目标 ≥ 0.7） |
| `bridge_rtt_ms` | number \| null | 是 | 跨端桥接最近 RTT（ms） |
| `host_ram_pct` | number \| null | 是 | Windows 宿主机内存占用百分比（红线：持续 > 92% 触发降载预案） |
| `host_cpu_pct` | number \| null | 是 | Windows 宿主机 CPU 占用百分比 |
| `wsl_ram_mb` | number \| null | 是 | WSL2 内存占用（MiB） |
| `m2_fps` | number \| null | 是 | 机载视觉检测实际处理帧率 |
| `m3_fps` | number \| null | 是 | 指挥官手势端实际帧率 |
| `m3_p95_ms` | number \| null | 是 | 手势端到端 P95 延迟（ms，目标 < 100 ms） |
| `m4_asr_rtf` | number \| null | 是 | 最近一次语音识别 RTF |
| `node_health` | object | 是 | 各模块存活状态字典（`true` / `false`） |
| `ts_ms` | integer | 是 | UTC Epoch 毫秒时间戳 |

```json
{
  "schema_version": "1.0",
  "gazebo_rtf": 0.84,
  "bridge_rtt_ms": 4.2,
  "host_ram_pct": 74.5,
  "host_cpu_pct": 42.1,
  "wsl_ram_mb": 1920.0,
  "m2_fps": 8.0,
  "m3_fps": 29.5,
  "m3_p95_ms": 49.8,
  "m4_asr_rtf": 0.048,
  "node_health": {
    "m1_sim_nav": true,
    "m2_vision": true,
    "m3_gesture": true,
    "m4_speech": true,
    "m5_brain": true
  },
  "ts_ms": 1764912050000
}
```

---

## 五、7 态状态机跃迁与 4 级安全互锁硬约束

### 5.1 4 级安全优先级（严格抢占顺序 `L0 > L1 > L2 > L3`）

| 优先级 | 触发来源 | 仲裁器强制动作 |
|---|---|---|
| **L0（最高急停）** | M3 `Open_Palm` / M4 `commander` 最终句急停口令 / M6 GUI `estop` / `host_bridge` 心跳超时 `> 1000 ms`（本地单调时钟）/ 关键节点异常 `node_fault`（`/scan` 或 `/odom` 连续超时 `> 1000 ms`（本地单调时钟），或 `/navigate_to_pose` Action Server 不可用） | 绕过 M5 立即置 `state="ESTOP"`, `estop_locked=true`；立即 Cancel Nav2 Goal；持续向 `/cmd_vel_safe` 发布全零速度；**普通手势/语音/任务指令一律不可解除** |
| **L1（近距防撞）** | `/scan` 前向扇区（默认 $\pm 35^\circ$）最小距离 `< 0.25 m` | 强制截断 `/cmd_vel_safe` 正向线速度（`linear.x = 0.0`），仅允许零速或原地安全转向脱离 |
| **L2（人工干预）** | 指挥官有效 `pause` / `resume` / `return_home` / `navigate_to`（来自 M3 手势、M5 校验后任务或 M6 GUI） | 抢占当前自主探索或导航，取消旧 Nav2 Goal 并切换目标状态 |
| **L3（自主执行）** | 已批准的 `NAVIGATING` / `EXPLORING` / `RETURNING` 任务 | 转发 `/cmd_vel_nav` 至 `/cmd_vel_safe`（仍受 L0 与 L1 实时兜底裁剪） |

### 5.2 关键状态约束
1. **L0 急停复位条件**：仅当 `estop_locked == true` 且收到 `/hri/gui_cmd` 中 `cmd == "reset_estop"` **且** `operator_confirm == true` **且** `can_reset_estop == true`（`host_bridge` 心跳恢复、关键节点无 `node_fault` 且激光雷达前向无贴脸障碍）时，方可解除锁定并回到 `IDLE`。
2. **进入 `INTERACTING`（双对象询问）前置条件**：必须同时满足 ① 收到 M2 有效发现事件（`status == "confirmed"` 且 `victim_audio_id != null` 且 `interaction_state == "unvisited"`），② 机器人已到达安全观察点并满足 `robot_stopped == true`（持续零速 **≥ 0.5 s**，由 M6 确认）。进入后 M6 发布 `/hri/victim_audio_req`。
3. **退出 `INTERACTING` 与台账回传（防旧回包串台）**：M4 播报询问并读取绑定音频回传 `/hri/asr_text`（`source_role="victim_sim"`）后，由 M5 解析并发布 `/hri/task_cmd`。M6 **仅在同时满足以下 5 项条件**时按台账回包退出 `INTERACTING`：
   - ① 当前系统状态为 `INTERACTING`；
   - ② 收到 `/hri/task_cmd` 且 `action == "update_victim_record"`、`source_role == "victim_sim"`、`validated == true`；
   - ③ `params.target_id == active_target_id` **且 `trace_id == active_session_id`**（匹配本次 `/hri/victim_audio_req` 发出的 `session_id`）；
   - ④ 未过期（UTC Epoch `now_ms - ts_ms <= ttl_ms`）；
   - ⑤ `params.interaction_state` 为终态 `"responded"` 或 `"no_response"`。
   - 若超过**本地单调时钟**保护超时 `timeout_ms + 5000 ms` 仍未收到有效匹配回包，M6 亦安全退出 `INTERACTING`（按原任务队列恢复 `NAVIGATING`/`RETURNING` 或回到 `IDLE`）；M6 GUI 仅响应 `validated == true` 的 `update_victim_record`，按 `string[]` 读取 `params.clues` 并同步更新对应目标的 `interaction_state`。

---

## 六、共享地图区域配置契约（`interfaces/zones.json`）

为防止 M5（自然语言槽位校验“去东侧 A 区”）与 M1（Nav2 地图坐标）脱节，M1 与 M5/M6 共用仓库内 `interfaces/zones.json`。

- **结构与几何强校验规则（由 `validate_contract.py` 强制执行）**：
  1. `bounds_xy` 必须严格递增：`min_x < max_x` 且 `min_y < max_y`；
  2. `zones` 至少包含 1 个区域，且每个区域的 `waypoints` 至少包含 1 个航点；
  3. `home` 与全部 `waypoints` 的 `(x, y)` 必须落在 `bounds_xy` 闭区间 `[min_x, max_x] × [min_y, max_y]` 内；
  4. **实际可达性核验**：第 14 周初 M1 搭建废墟 Gazebo 地图并导出 `/map` 后，须用 Nav2 实地验证 `home` 与各区航点可达，更新本文件后经 M1 与 M6 共同审定 PR 合入 `main`。

> **注意**：下方 JSON 中的坐标与边界为**占位示例（Placeholder）**，待 M1 实测更新。

```json
{
  "schema_version": "1.0",
  "map_frame": "map",
  "bounds_xy": {
    "min_x": -8.0,
    "max_x": 8.0,
    "min_y": -6.0,
    "max_y": 6.0
  },
  "home": {
    "name": "起始安全区",
    "x": -2.0,
    "y": -0.5,
    "yaw": 0.0
  },
  "zones": {
    "zone_A": {
      "aliases": ["A区", "东侧A区", "东区"],
      "waypoints": [
        { "x": 2.5, "y": 1.2, "yaw": 0.0 },
        { "x": 4.0, "y": 1.2, "yaw": 1.57 }
      ]
    },
    "zone_B": {
      "aliases": ["B区", "通道B区", "北侧区域"],
      "waypoints": [
        { "x": 1.0, "y": 3.5, "yaw": 1.57 }
      ]
    },
    "zone_C": {
      "aliases": ["C区", "西侧废墟", "南侧区域"],
      "waypoints": [
        { "x": -1.5, "y": -3.0, "yaw": -1.57 }
      ]
    }
  }
}
```

---

## 七、Windows 宿主机 `rosbridge` 最小连接参考模板

M3 / M4 / M5 / M6-GUI 组员可直接基于以下最小 Python 片段收发上述自定义 JSON Topic（依赖仅需 `pip install websockets`）：

```python
import asyncio
import json
import time
from websockets.asyncio.client import connect

ROSBRIDGE_URL = "ws://127.0.0.1:9090"

async def demo_rosbridge():
    # 必须显式关闭 proxy 和 compression（EXP-001 已验证）
    async with connect(ROSBRIDGE_URL, open_timeout=5, proxy=None, compression=None) as ws:
        # 1. 声明要发布的话题
        await ws.send(json.dumps({
            "op": "advertise",
            "topic": "/hri/gesture_event",
            "type": "std_msgs/msg/String",
        }))
        # 2. 订阅系统状态话题
        await ws.send(json.dumps({
            "op": "subscribe",
            "topic": "/system/state",
            "type": "std_msgs/msg/String",
        }))
        # 3. 发送一条符合契约的 JSON 事件
        payload = {
            "schema_version": "1.0",
            "event_id": "gest-test-001",
            "gesture": "Open_Palm",
            "confidence": 0.95,
            "fsm_state": "ACTIVE",
            "hold_ms": 120,
            "ts_ms": int(time.time() * 1000),
        }
        await ws.send(json.dumps({
            "op": "publish",
            "topic": "/hri/gesture_event",
            "msg": {"data": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))},
        }))

        raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
        packet = json.loads(raw)
        if packet.get("op") == "publish" and packet.get("topic") == "/system/state":
            state_obj = json.loads(packet["msg"]["data"])
            print("Received /system/state:", state_obj["state"])

if __name__ == "__main__":
    asyncio.run(demo_rosbridge())

```

---

## 八、第 13 周末契约冻结检查清单（W13 启动会确认）

本周末（11/28–11/29）启动会前，请 M1 与 M6 先核对以下数值，随后全员 6 人在群内确认冻结并升级版本为 `v1.0-frozen`：

- [ ] **全局传输参数**：确认 `ROS_DOMAIN_ID=41`、`ws://127.0.0.1:9090`、`RESCUEBOT_ASSETS_DIR=C:\rescuebot_assets` 无冲突。
- [ ] **关键可调阈值（M1 + M6 确认）**：
  - `L1` 前向防撞距离阈值（当前拟定 `0.25 m`，前向扇区 $\pm 35^\circ$）；
  - `/hri/victim_audio_req` 等待被困人员回应超时 `timeout_ms`（当前拟定 `8000 ms`，M6 保护退出超时 `timeout_ms + 5000 ms`）；
  - `/system/heartbeat`（限定 `client_id="host_bridge"`）与关键节点异常 `node_fault`（`/scan`、`/odom`）断连触发 L0 急停阈值（当前拟定 `1000 ms`）；
  - `interfaces/zones.json` 占位坐标待 M1 周一～周二废墟地图落盘并经 Nav2 核验后，由 M1 与 M6 共同审定更新。
- [ ] **全员签署确认**：
  - [ ] M1 冯维翰（仿真 / SLAM / Nav2 / `zones.json` / `rosbag2` 供给）
  - [ ] M2 胡子云（`/hazard/detections` 发布与 RGB-D 反投影）
  - [ ] M3 郭佳祺（`/hri/gesture_event` 发布与 4 类主控映射对齐）
  - [ ] M4 李昊睿（`/hri/asr_text` 发布，订阅 `/hri/tts_text` 与 `/hri/victim_audio_req`）
  - [ ] M5 刘芷仪（`/hri/task_cmd` 与 `/hri/tts_text` 发布，双层校验器与双角色隔离）
  - [ ] M6 谷青原（唯一发布 `/cmd_vel_safe`、`/system/state`、`/system/metrics`、`/hri/victim_audio_req` 与 GUI）
