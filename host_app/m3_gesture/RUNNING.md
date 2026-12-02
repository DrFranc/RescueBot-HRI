# M3 本地运行与交接说明

所有命令在仓库根目录运行。

## 环境
Windows，64位Python 3.10.11。
依赖版本见requirements-lock.txt。
模型路径：C:\rescuebot_assets\models\gesture_recognizer.task。
摄像头固定640×480，设备编号0。
M3无需安装WSL2、ROS 2或rclpy。

## 激活
在当前PowerShell窗口依次运行：
    Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
    & "C:\rescuebot_envs\m3_gesture\Scripts\Activate.ps1"
    $env:RESCUEBOT_ASSETS_DIR = "C:\rescuebot_assets"

## 安装依赖
在已创建并激活的虚拟环境中运行：
    python -m pip install -r host_app/m3_gesture/requirements-lock.txt
    python -m pip check

## 本地运行
    python -X utf8 host_app/m3_gesture/preview.py --dry-run --record

默认无参数时仅预览。--dry-run打印事件，--record保存逐帧预测。
记录位于experiments/m3_gesture，不保存图像。
Geometry是几何规则预测，仅用于对照，不参与控制。
点击预览窗口后按Q或Esc退出。

## 参数
进入阈值：Open_Palm=0.63，Thumb_Up=0.63，Thumb_Down=0.68，
Closed_Fist=0.75，Victory=0.75。
张掌确认120 ms，其余400 ms；维持低阈值0.50，释放冷却300 ms。
IDLE等待，CANDIDATE连续确认，进入ACTIVE时输出一次事件。
ACTIVE是识别状态，不代表机器人已执行。
张掌短确认可抢占其他激活手势。

## 测试
    python -X utf8 -m unittest discover -s host_app/m3_gesture -p "test_*.py" -v
    python -X utf8 interfaces/validate_contract.py --self-test
    python -X utf8 host_app/m3_gesture/replay.py host_app/m3_gesture/synthetic_replay.jsonl

合成序列和连接测试替身只验证逻辑，不代表真实性能。
回放使用当前代码参数并重新生成event_id。
旧记录用新参数回放属于重新分析，不能冒充原运行结果。
geometry_label不是人工真值。

## 主力机联调
M1/M6准备好rosbridge及仿真后运行：
    python -X utf8 host_app/m3_gesture/preview.py --publish

--publish与--dry-run互斥。
连接ws://127.0.0.1:9090，proxy=None，compression=None。
发布/hri/gesture_event，std_msgs/msg/String的data承载紧凑JSON。
异常会报错，不自动重发旧事件。
发送返回不等于M6已接收或机器人已执行。
M3不发布底盘速度，不解除急停锁定。

## 证据与未完成项
参数记录见experiments/m3_gesture/calibration-v1.json和calibration-v2.json。
当前参数下曾完成五类各一次触发；另一次Thumb_Up漏触发，保留原记录。
一次模型与规则一致率434/470，约92.3%，不是准确率。
一次813帧耗时：P50=29.76 ms，P95=50.25 ms，最大116.70 ms。
耗时从读取摄像头帧开始至模型返回，不含完整相机延迟、确认、网络或机器人响应。
有限无指令观察不能证明最终误触发率。
几何规则尚未正式评测，拇指方向规则依赖相机竖直朝向。
尚需人工真值6×6混淆矩阵、宏平均F1、正式消融及主力机闭环验证。
