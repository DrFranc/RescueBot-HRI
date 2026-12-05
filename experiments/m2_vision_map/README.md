# M2 离线实测与联调交接

## M1 原始 bag

`m1_ruins_sample` 录制跨度 46.78 仿真秒，SQLite 共 12,502 条消息，10 个必备话题均非空，278 组严格同时间戳 RGB、Depth、CameraInfo。DB3 的 SHA-256 为 `63f30dbea695a753740feb646b4a88283aa79f77f1364f96c675e79b45a633d4`，与 [M1 交付记录](../m1_sim_nav/w14/bag_sha256.txt) 一致。

Windows 上从原始 bag 解码并用录制的 TF 对时间戳插值。8 Hz 限频实际处理 176 组，其中 171 组有完整 TF。以下 FPS 为单线程检测、反投影和点变换计算吞吐，排除 bag 读取、ROS 传输、抓拍和上限限频。

| 检测宽度 | 精确率 / 召回率 | 核心 FPS | P95 计算时长 | 单帧确认 → 去重确认 | `map` 对 `world` 平均 XY 偏差 |
| --- | --- | ---: | ---: | ---: | ---: |
| 640 | 21/21 / 21/21 | 149.1 | 10.31 ms | 127 → 4 | 4.74 cm |
| 320 | 21/21 / 21/21 | 326.1 | 4.98 ms | 126 → 4 | 4.84 cm |

[消融实验对照图](offline/m2_ablation.png)

- 从限频后画面按处理顺序每隔 6 帧等距抽一帧，人工看图标注完整可见的 ArUco 编码方形及 ID，截断的方形标为不可见。30 帧里有 21 个可见标志、9 帧没有完整标志。以检测 ID 集合与该标注比对。320 档在全集比 640 档少一次有效 H01 定位，等距标注子集没有覆盖该帧。
- 两档都各确认 V01、V02、H01、H02 一次，各另产生一条早期 `tf_missing` 事件，坐标为 `null`。5 条事件都通过原仓库校验器。按每目标首条保留计，640/320 档单帧输出的重复比例分别为 123/127 与 122/126，去重后均为 0/4。
- 距离按有效反投影的逐帧 `map` XY 与 M1 提供的 Gazebo `world` 真值求欧氏差再按帧平均，包含两坐标系的对齐差和 SLAM 漂移。640 档各目标平均偏差为 V01 5.94 cm、V02 3.61 cm、H01 3.17 cm、H02 2.01 cm。样本来自同一 bag，验收主力机的导航、交互与实时性能仍需 Gate 2 实测。
- 复验重复了 640/320 两档和姿态实验。检测计数、反投影偏差、重复率和各遮挡级别的 F1 均与首轮一致。核心 FPS 有跑次波动，复验分别测得 475.0 和 1134.8，表中保留首轮同次对照的计时。

## ROS 2 Humble 话题回放

在便携 Windows Humble（Python 3.10 / OpenCV 4.11.0 / Fast DDS）上运行 M2 节点，用 `ros2 bag play` 以原速回放实包。M2 使用仿真时钟、640 px、BEST_EFFORT depth=1，独立 DDS 订阅者对收到的 `std_msgs/msg/String` 做契约校验，并检查消息指向的抓拍文件。

`colcon build --packages-select m2_vision_map` 在同一环境成功。安装后 `ros2 pkg executables m2_vision_map` 找到节点入口，`ros2 launch m2_vision_map vision.launch.py --show-args` 成功读取 launch，确认 `use_sim_time` 默认值为 `true`。

复验从安装产物执行 `ros2 launch m2_vision_map vision.launch.py`，观察到 1 个检测发布端和 3 个相机订阅端，再按原速播放实包。四个目标各出 1 条确认，另有 1 条早期 `tf_missing`，5 条事件通过契约并指向实际抓拍。Windows 便携版用同一盘的纯英文源代码、Python、构建和安装路径启动。[安装后启动复验](native_replay/installed_launch_check.json)

| 回放条件 | `confirmed` | `needs_review` | 契约通过 |
| --- | --- | --- | --- |
| 相机三话题和完整 TF | V01、V02、H01、H02 各 1 条 | 1 条 `tf_missing` | 5/5 |
| 同包仅播放相机三话题 | 0 条 | 四个目标各 1 条 `tf_missing`，`map_xy` 均为 `null` | 4/4 |

正常回放 4 条确认事件的 `map` XY 对 M1 `world` 真值偏差分别为 V01 0.45 cm、V02 1.64 cm、H01 1.02 cm、H02 1.97 cm。这里每个目标只有一个去重后发布点，与前面的逐帧偏差使用不同分母。原始输出见 [正常回放](native_replay/normal_events.jsonl) 和 [缺 TF 回放](native_replay/no_tf_events.jsonl)。

## A / D 场景接口联调

用 M5 `a8e496c` 和 M6 `0561c19` 的实际实现消费上面的 ROS 捕获消息。地图取自同一个 M1 bag 的最后一帧 `/map`，尺寸 196 × 166。

- **A 场景语义点**在 M6 实际 Tk 界面的图层内出现 4 个确认标记，4 条缺 TF 记录只进台账。M5 接收了 4 个确认坐标，缺 TF 记录没有产生坐标。
- **D 场景 V01 交接**用受控单调时钟和里程计检查 0.5 秒停稳条件。移动中和停稳不足 0.5 秒时均为 0 条询问。停稳后发出 1 条 `victim_audio_req`。旧会话的模拟 ASR 被丢弃，匹配会话分别验证 `responded` 和 `no_response`。两种回包都通过契约，M6 均回到 `IDLE`，重复检测未再次触发询问。
- 正常与缺 TF 检测、以及地图来自实包。里程计停稳时序与最终 ASR 是受控输入。主力机上的 Gazebo 实时运行、在线语音、Nav2 与 RTF 仍由团队在 Gate 2 联合验收。[下游联调原始结果](native_replay/downstream_smoke.json)

## 姿态专项

MediaPipe Pose Landmarker Lite CPU 推理。四张有来源的原始图像含两张站立和两张平躺，两类每种遮挡各有 6 个派生样本。每张图做 `-8° / 0° / +8°` 变体。遮挡分别沿人体长轴覆盖图像末端 35%，或覆盖中部 37%–67%。平躺用作 `fallen` 外观线索的参照，照片没有跌倒过程，也没有用于评估伤情。`unknown` 对真实类别计为漏报。

| 条件 | 样本数 | 站立 F1 | 平躺 F1 | Macro F1 | `unknown` |
| --- | ---: | ---: | ---: | ---: | ---: |
| 无遮挡 | 12 | 1.000 | 1.000 | 1.000 | 0 |
| 末端遮挡 | 12 | 0.000 | 1.000 | 0.500 | 6 |
| 中部遮挡 | 12 | 0.000 | 0.833 | 0.417 | 6 |

中部遮挡有一张派生站立图被误判为 `fallen`，另有一张平躺图输出 `unknown`。36 个派生样本共享 4 张原图，结果用于排查遮挡误判，不代表废墟场景的泛化性能。Gazebo 主闭环继续使用 ArUco，半蹲规则未在这组图片上评估。

- `Tadasana.jpg` 为 Hindisign 的站立样例，CC BY-SA 4.0。[原图与许可](https://commons.wikimedia.org/wiki/File:Tadasana.jpg)
- `LOC_standing.jpg` 为美国国会图书馆的站立档案照片，馆方标注在美国无已知出版限制。[馆藏条目](https://www.loc.gov/pictures/item/2005692477/)
- `Shavasana.jpg` 为 Joseph Renger 的平躺瑜伽照片，CC BY-SA 3.0。[原图与许可](https://commons.wikimedia.org/wiki/File:Shavasana.jpg)
- `Man_in_supine_position.jpg` 为 Apers0n 的仰卧照片，CC BY-SA 3.0。[原图与许可](https://commons.wikimedia.org/wiki/File:Man_in_supine_position.jpg)
- `pose_landmarker_lite.task` 为 MediaPipe 官方 float16 Lite 权重，SHA-256 `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a`。[模型说明](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker)

## 复现和交接

离线实验用 Python 3.12、OpenCV 5.1.0、Rosbags 0.11.11、SciPy 1.16.2 与 MediaPipe 1.3.0。将模型和原图放在本地资产目录后，在仓库根目录执行。`<...>` 替换为本机路径。

```text
python -m pip install opencv-contrib-python==5.1.0.95 rosbags==0.11.11 scipy==1.16.2 mediapipe==1.3.0
python experiments/m2_vision_map/evaluate_bag.py <bag目录> <输出目录> --labels experiments/m2_vision_map/visible_markers.csv
python experiments/m2_vision_map/evaluate_pose.py <模型.task> <四张原图目录> <输出目录>
python experiments/m2_vision_map/plot_metrics.py experiments/m2_vision_map/offline <对照图.png>
python experiments/m2_vision_map/check_downstream.py <M5工作区> <M6工作区> <bag目录> <联调输出.json>
```

[离线记录](offline/) 保存原始指标、有效点位、契约消息和姿态逐图结果。生成图表需要 Matplotlib。下游复验另外使用 Windows Tk、Pillow 和 M6 的 `websockets` 依赖。运行时抓拍留在本地资产目录。主力机按 [M2 运行说明](../../ros2_ws/src/m2_vision_map/README.md#8-m2-构建运行与回放自检) 采样 `/hazard/detections`，在 Gate 2 核验 A 场景语义地图，并在 D 场景用 V01 验证 M6 停稳后发起询问。
