# 废墟智援 V2.0 空地协同联调包

本目录供组长审阅和复测。基线为团队发放的 RescueBot Team V2.0 离线包。GitHub 主分支未包含该包的 `fleet` 工程，因此这里按离线目录结构提供 37 个新增或修改文件，不改动主线的 ROS 契约、其他成员的模块或原有实验记录。

[查看与原版 V2.0 的对比报告](CHANGE_REPORT.md)

## 建议审阅顺序

1. [任务调度](overlay/RescueBot-HRI/fleet/mission.py) 和 [编队动作](overlay/RescueBot-HRI/fleet/orders.py)。重点看手动派单、核查范围、全队物资联动与急停。
2. [口令解析](overlay/RescueBot-HRI/fleet/language.py)、[提案校验](overlay/RescueBot-HRI/fleet/control.py) 和 [本机服务](overlay/RescueBot-HRI/fleet/desk.py)。新动作要经过人工确认，人员回答不进入指挥口令入口。
3. [Gazebo 场景](overlay/RescueBot-HRI/fleet/park.py)、[ROS 适配](overlay/RescueBot-HRI/fleet/ros_link.py)、[视觉定位](overlay/RescueBot-HRI/fleet/vision.py) 和 [高度栅格](overlay/RescueBot-HRI/fleet/sensors.py)。
4. [三维沙盘与指挥台](overlay/RescueBot-HRI/fleet/web)、[前端测试台](overlay/前端重构/测试环境) 与 [静音复测](overlay/后端联调/工具/真实仿真复测.py)。

## 先在仓库内检查

在本目录运行 Python 3.10+ 和 Node.js 命令。第一项核对提交文件，第二项执行独立的地图数据测试，不启动仿真。

```powershell
python -X utf8 -B .\verify.py
node .\overlay\后端联调\工具\验证位姿回退.cjs
```

## 在 V2.0 离线副本复测

先复制一份完整的原版离线包并退出仿真。下列路径为示例，目标目录应同时有 `一键启动.cmd`、`setup`、`runtime` 和 `RescueBot-HRI\fleet`。不要指向 Git 仓库。保留原版副本以便回退。

```powershell
$dest = 'D:\RescueBot-review\RescueBot'
if (!(Test-Path -LiteralPath "$dest\RescueBot-HRI\fleet\acceptance.py")) { throw '请确认离线包副本路径' }
Copy-Item -Path .\overlay\* -Destination $dest -Recurse -Force
python -X utf8 -B .\verify.py $dest
Set-Location -LiteralPath $dest
& .\runtime\speech\python.exe -B -X utf8 -u .\后端联调\工具\真实仿真复测.py
```

静音复测使用离线包配置的 WSL2、ROS 2 Humble、Gazebo 和语音模型。运行前需按原包说明完成配置。程序在本轮启动日志的 `replay` 目录写入三路仿真视频、`checks.json` 和观测记录。复测结束后可双击一键启动体验正常模式。勿把本机录音、个人日志、环境、密钥及模型权重推送到仓库。

前端隔离回归需装有 Edge 和 Node.js。在更新后的离线副本根目录运行以下命令。

```powershell
$env:RESCUE_PY = (Resolve-Path .\runtime\speech\python.exe).Path
Set-Location .\前端重构\测试环境
foreach ($suite in 'dispatch','safety','ui','orders') {
    node regress.mjs $suite
    if ($LASTEXITCODE -ne 0) { throw "$suite failed" }
}
```

## 版本切换与校验范围

`overlay.sha256` 只校验本次 37 个文件。原始离线包的全量校验清单描述旧版，覆盖后会出现预期差异。请保留原始清单用于核对基线。

`optional/前端重构` 另存三版切换工具，供具有原版、第一轮及联调版备份的维护者审阅。该工具依赖 `前端重构/web-original`、`web-round1`、`backend-original` 及 `后端联调/更新前`、`后端联调/联调版`。版本快照由离线包维护，不随补丁发布。普通复测只需 `overlay`，不要将 `optional` 一并覆盖。
