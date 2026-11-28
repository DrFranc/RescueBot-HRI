# RescueBot-HRI（废墟智援）

北京邮电大学《智能交互机器人技术与应用》课程小组项目。仿真移动机器人在废墟场景中完成航点巡检、灾情标注和模拟被困人员询问，指挥官可通过手势、语音或 GUI 介入。中央仲裁器以 7 态状态机和 4 级安全互锁管理导航与底盘控制。

> **必读文档导航（人机双读，开始开发前必看）**：
> [协作约束 AGENTS.md](AGENTS.md) ｜ [团队推进与阻塞破除 COLLABORATION.md](COLLABORATION.md) ｜ [统一接口契约 interfaces/CONTRACT.md](interfaces/CONTRACT.md) ｜ [架构决策 DECISIONS.md](DECISIONS.md)

## 架构与分工

1. **端 · WSL2 仿真机器人**运行 Gazebo、SLAM、Nav2、RGB-D 灾情检测与中央仲裁器。M6 独占底盘速度入口 `/cmd_vel_safe`。
2. **边 · Windows 宿主机**直接读取摄像头和麦克风，运行手势、流式语音、任务大脑客户端与指挥 GUI。通过本机 rosbridge 收发业务消息。
3. **云 · LLM API**提供工具调用。M5 在本地维护 SOP 检索、会话权限及任务校验，通过后才交由 M6 仲裁。

| 成员 | 职责 | 推荐分支 | 工作目录（含个人任务书） |
|---|---|---|---|
| M1 冯维翰 | 废墟仿真、SLAM、Nav2、地图区域 | `feat/m1-sim-nav` | [ros2_ws/src/m1_sim_nav](ros2_ws/src/m1_sim_nav/README.md) |
| M2 胡子云 | 机载视觉检测、RGB-D 反投影、语义地图 | `feat/m2-vision` | [ros2_ws/src/m2_vision_map](ros2_ws/src/m2_vision_map/README.md) |
| M3 郭佳祺 | `640×480` MediaPipe 手势与三态迟滞 | `feat/m3-gesture` | [host_app/m3_gesture](host_app/m3_gesture/README.md) |
| M4 李昊睿 | VAD、FunASR、流式 TTS 和双对象音频 | `feat/m4-speech` | [host_app/m4_speech](host_app/m4_speech/README.md) |
| M5 刘芷仪 | 云 LLM 工具调用、SOP RAG 和双对象会话 | `feat/m5-brain` | [host_app/m5_brain](host_app/m5_brain/README.md) |
| M6 谷青原 | 仲裁与互锁、rosbridge、四宫格 GUI 和遥测 | `feat/m6-arb-gui` | [ros2_ws/src/m6_arbitrator](ros2_ws/src/m6_arbitrator/README.md)、[host_app/m6_gui](host_app/m6_gui/README.md) |

各成员在自己的目录独立开发。公共 Topic、ROS 2 Action、JSON 字段和冻结流程以 [接口契约](interfaces/CONTRACT.md) 为准。M1、M5、M6 共享 [区域配置](interfaces/zones.json)，当前坐标为占位值，待 M1 导出废墟地图后按实测坐标更新。

## 开发环境

- **Windows** 上的 M3、M4、M5 使用纯 Python 开发，无需安装 WSL2 或 ROS 2。M6 GUI 同样运行在 Windows。各模块先用契约样例跑独立测试，整机联调时在主力机 Windows 端连接本机 WSL2 rosbridge。
- **本地资产**统一放在纯英文路径 `C:\rescuebot_assets`（WSL2 侧通过 `/mnt/c/rescuebot_assets` 访问同一目录）。Windows 中文路径可能导致 MediaPipe 模型加载失败。目录下按用途放入 `models`、`bags`、`victim_audio`、`evidence` 和 `sop_kb`。

  ```powershell
  $env:RESCUEBOT_ASSETS_DIR = 'C:\rescuebot_assets'
  ```

- **主力机 WSL2** 使用 Ubuntu 22.04、ROS 2 Humble、Gazebo 11。启动 Gazebo、ROS 2 节点与桥接前在 WSL2 终端设置如下变量。所有 WSL2 ROS 2 节点使用 `use_sim_time:=true`。

  ```bash
  source /opt/ros/humble/setup.bash
  export ROS_DOMAIN_ID=41
  export ROS_LOCALHOST_ONLY=1
  export GALLIUM_DRIVER=d3d12
  export MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA
  ```

- **跨端收发**使用 `ws://127.0.0.1:9090`，Windows 客户端连接时显式设置 `proxy=None, compression=None`。业务话题用 `std_msgs/msg/String`，`data` 中放紧凑 UTF-8 JSON。启动辅助与消融实验分别放在 [scripts](scripts/) 和 [experiments](experiments/)。

## 契约工具

在仓库根目录运行。前两条命令只依赖 Python 标准库，适合各成员开始开发前检查契约。

```powershell
python -X utf8 interfaces/validate_contract.py --self-test
python -X utf8 interfaces/mock_publisher.py --dry-run --all
python -X utf8 interfaces/validate_contract.py --topic /hri/gesture_event payload.json
```

第三条命令逐条校验模块生成的 UTF-8 JSON。省略文件名时从标准输入读取。联调时可以向独立的测试 rosbridge 发一条 Mock 消息。每个所选 Topic 发布一次，`--all` 发布一轮。Mock 仅用于联调，实验指标使用团队实测数据。

```powershell
python -m pip install "websockets==15.0.1"
python -X utf8 interfaces/mock_publisher.py --topic /hri/gesture_event
```

## 5 分钟 Git 协作命令卡

仓库建好后，替换 GitHub 或 Gitee 私有仓库地址。以下以 M3 为例，各成员用自己的 `feat/mX-xxx` 分支和工作目录。

```powershell
git clone '替换为私有仓库地址' RescueBot-HRI
cd RescueBot-HRI
git switch -c feat/m3-gesture

# 完成修改和单测后，只暂存本次改动
git add -- host_app/m3_gesture/
git diff --cached --stat
git commit -m "feat(m3): add gesture module changes"

# 在个人分支同步最新 main，再重新跑本模块单测
git fetch origin
git merge origin/main
git push -u origin feat/m3-gesture
```

在 GitHub/Gitee 创建从个人分支到 `main` 的 PR，写清范围、契约影响和单测结果，由组员审核后合并。日常协作禁止直推 `main`。接口冻结后的变更由 M1 和 M6 按契约流程共同确认。
