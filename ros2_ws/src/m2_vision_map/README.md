# M2 机载视觉检测、姿态线索与二维语义地图（个人任务书）

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 2 胡子云
- **Git 分支**：`feat/m2-vision`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `ros2_ws/src/m2_vision_map/` 及个人实验目录 `experiments/m2_vision_map/`。
- **运行环境**：WSL2 Ubuntu 22.04 + ROS 2 Humble（`use_sim_time:=true`，`ROS_DOMAIN_ID=41`，`ROS_LOCALHOST_ONLY=1`）。Windows 侧共享资产目录 `C:\rescuebot_assets\` 在 WSL2 内通过 `/mnt/c/rescuebot_assets/` 访问（`export RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets`，下含 `models/`、`bags/`、`evidence/`），避免中文路径问题。

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../../AGENTS.md) ｜ [COLLABORATION.md](../../../COLLABORATION.md) ｜ [DECISIONS.md](../../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../../interfaces/CONTRACT.md) §2.3–2.4、§3、§4.1
- 契约校验工具：[interfaces/validate_contract.py](../../../interfaces/validate_contract.py)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §2.5、§2.11、§2.12。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/03）
1. **低占用 RGB-D 订阅与检测（5–10 Hz 降频）**：
   - 订阅 `/camera/image_raw`、`/camera/depth/image_raw`、`/camera/camera_info`（QoS 强制 `BestEffort, depth=1` 丢弃陈旧帧防积压）。
   - 优先实现**语义标志物 / ArUco 标志**（或轻量 ONNX 目标检测）识别，输出唯一事件 ID、目标编号（`V01`/`H01`）、类别与图像证据保存路径。
2. **RGB-D 像素反投影 + TF2 + 空间多帧去重**：
   - 利用内参 $(f_x, f_y, c_x, c_y)$ 与有效深度 $Z$ 计算相机系三维坐标，按对应时间戳查 `TF2(map <- camera_optical_frame)` 投影至 `map` 坐标。
   - 实现同类别空间距离门限 + 多帧关联去重，抑制同一目标重复标注。
3. **强制对齐 `validate_contract.py` 校验硬规则**：
   - 仅当深度有效、TF 存在且置信度达标时，发布 `status="confirmed"`、`review_reason=null`、`map_xy=[x, y]`；
   - **当深度无效（`NaN`/`Inf`/超量程）、TF 缺失或置信度不足时，必须设 `status="needs_review"`、`map_xy=null` 及对应 `review_reason`**（`invalid_depth` / `tf_missing` / `low_confidence`）；
   - 非人员类别（非 `victim_marker` / `victim_person`）必须设 `victim_audio_id=null`；
   - `pose_cue` 仅作外观姿态线索（`standing`/`crouching`/`fallen`/`unknown`），**严禁推断伤情或生命体征**。
4. **倒地姿态线索专项模块**：基于轻量化 YOLO-pose / MediaPipe Pose 在授权或合成图像素材上开发并完成离线评估。
5. **DoD 自检**：将模块输出的 JSON 样本喂入 `python -X utf8 interfaces/validate_contract.py --topic /hazard/detections` 通过校验，并编写单元单测覆盖无效深度/缺失 TF 分支。

## 4. 关键阻塞点与上下游交接协议
- **阻塞 B1（12/01 前）**：缺少真实仿真 RGB-D 与 TF2 时，先完成数学反投影单测与合成素材姿态脚本。
- **破阻接收（12/01 晚）**：从 **M1 冯维翰** 接收 `rosbag2` 数据包放到 `C:\rescuebot_assets\bags\`，用 `ros2 bag play <bag> --loop` 离线回放（无需启动 Gazebo）调通真实反投影与 `/hazard/detections` 发布。
- **对外交付（12/06 晚前）**：提交 PR 至 `main`，确保 **M5、M6** 能稳定收到带 `V01`（`victim_audio_id="V01"`）与 `needs_review` 的真实检测消息。

## 5. Gate 1 / Gate 2 联调接入指南
- **Gate 2（12/07 – 12/08）**：在主力机已跑通的 `M1 + M6 + M3 + M5` 骨架上接入 M2 节点，验证场景 A（正确标注语义地图）与场景 D（发现 `V01` 并满足停稳条件后触发 M6 进入 `INTERACTING` 发起主动询问）。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 对照报告 §2.11 与 §2.12 节目标（目标召回率 ≥ 85%、平均定位误差 ≤ 0.5 m），在 `experiments/m2_vision_map/` 留存真实日志与图表：
  - **对比实验条件**：输入分辨率（`640` vs `320` 帧率与精确率/召回率对照，ADR-002）；单帧直出 vs 多帧空间去重（重复标记率对比）；不同遮挡条件下的姿态线索 F1；RGB-D 反投影 `map` 坐标定位误差。
  - **必出指标**：检测**精确率（Precision）与召回率（Recall）**、姿态 F1、地图定位误差、重复标记率、FPS。
  - **红线重申**：所有精度、召回、定位误差与 FPS 必须来自实测运行，严禁使用 Mock 填充报表。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：ArUco/语义标志物 + RGB-D 反投影 + 多帧去重 + “待核查”机制稳定接入主闭环；倒地姿态在合成/授权素材上完成专项对照实验。
- **进阶止损（ADR-003）**：Gazebo 虚拟人实时多帧融合姿态估计与回环重投影仅作进阶；仅当 W14 在仿真中实测姿态 F1 ≥ 0.80 且不拖垮 RTF 时才并入主闭环。

## 8. M2 构建、运行与回放自检

在 Ubuntu 22.04 / ROS 2 Humble 的仓库根目录用 Bash 执行：

```bash
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=41 ROS_LOCALHOST_ONLY=1
export RESCUEBOT_ASSETS_DIR=/mnt/c/rescuebot_assets
sudo apt install ros-humble-message-filters ros-humble-tf2-ros-py python3-numpy python3-opencv
python3 -c 'import cv2; assert hasattr(cv2, "aruco")'
python3 -m unittest discover -s ros2_ws/src/m2_vision_map/test -v
python3 -X utf8 interfaces/validate_contract.py --self-test
(cd ros2_ws && colcon build --packages-select m2_vision_map --symlink-install)
source ros2_ws/install/setup.bash
ros2 launch m2_vision_map vision.launch.py
```

在同一 ROS 域的第二个终端启动订阅，在第三个终端播放包。两端均先加载 ROS 环境并设置上述 ROS 环境变量。播放时由 `--clock` 提供时钟，因此话题列表省略包内的 `/clock`。

```bash
# 第二个终端，仓库根目录
python3 experiments/m2_vision_map/capture_topic.py /tmp/m2-detections.jsonl --seconds 65

# 第三个终端，仓库根目录。第一次将 bag 拷到 WSL2 自己的磁盘。
cp -an /mnt/c/rescuebot_assets/bags/m1_ruins_sample /tmp/
ros2 bag play /tmp/m1_ruins_sample --clock 40 \
  --qos-profile-overrides-path experiments/m1_sim_nav/bag_qos.yaml \
  --topics /tf_static /tf /camera/image_raw /camera/depth/image_raw /camera/camera_info
```

另起干净的 M2 节点和采集进程，回放时把 `/tf` 和 `/tf_static` 从 `--topics` 列表移除，即可核对 `tf_missing` 且 `map_xy=null`。正式联调启动 M1 的实时相机与 TF，使用同一个 M2 launch。停止回放再启动现场节点，避免同时存在两组相机和 TF 发布者。

- 相机端严格匹配三条消息的 header 时间戳。使用 8 Hz 的处理上限和 BestEffort depth=1。TF2 使用图像时间戳，最长等待 0.35 秒。`ts_ms` 为发送时的 UTC Epoch 毫秒。
- 默认定位需要两帧在 1 秒内、同一已知标志 ID 的地图位置相距不超过 0.35 m。相对上次事件位置在半径内的重复观测会被抑制，状态变化会发布新事件。检测分数是最短边像素与 18 像素的比值上限 1.0，取值反映图像几何清晰度。
- V01/V02 音频 ID 与标志 ID 相同。H01/H02 使用 `unknown` 类别和空音频 ID，等待上游提供具体危险类别。证据路径相对 `RESCUEBOT_ASSETS_DIR`，例如 `evidence/V01_<event_id>.jpg`。M2 只发布初始 `unvisited` 状态，交互台账由下游管理。
- `ros2 run m2_vision_map vision_map --ros-args -p use_sim_time:=true -p detector_width:=320` 可切换低分辨率。ArUco 事件的 `pose_cue` 固定为 `unknown`，姿态模型和试验在独立离线流程中运行。
- 已测数据、标注口径和离线复跑方法见 [M2 实验记录](../../../experiments/m2_vision_map/README.md)。
