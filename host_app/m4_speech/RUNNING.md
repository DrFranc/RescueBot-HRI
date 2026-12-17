# M4 启动和主力机彩排

**急停优先用 GUI 或手势。语音只能辅助。** 询问、回应播放及最后 300 ms 内按 F8 也不会采纳指挥员语音。

在仓库根目录用 Windows PowerShell 运行。第一条会启用麦克风和外放，只在主力机仿真彩排且现场同意采音时使用。Ctrl+C 停止后运行第二条。

~~~powershell
& .\experiments\m4_speech\rehearse_live.ps1
& 'C:\rescuebot_envs\m4\Scripts\python.exe' -B -X utf8 experiments/m4_speech/summarize_live.py
~~~

- 默认场景 D 用半双工。场景 E 在第一条后加 `-Duplex ptt`。不要使用全双工。
- 只做静默自检时加 `-DryRun`。脚本用 mock_publisher，跳过真实播音、麦克风和桥接。
- 启动时核对解释器、模型和 V01、V02，做预检并预热询问缓存。声卡按默认设备名称匹配，输出优先 WASAPI，输入优先 MME。
- 找不到唯一设备时，根据列表加 `-InputName '麦克风全名' -OutputName '扬声器全名'`。不要沿用别人的编号。
- 本机离线模型在 `C:\rescuebot_assets\models`，两份 16 kHz 单声道 PCM16 回应在 `victim_audio`，模拟低信噪还需要 `m4_noise\machine.wav`。
- 预检要求 VAD 外至少 300 ms，询问时长加回应时长再加 800 ms 不超过 11 s。运行时的噪声参考下限仍为 50 ms。
- 普通 TTS 使用 SAPI 语速 2。询问语使用语速 4，每段末尾保留至多 120 ms 静音，真人录音按原速播放。
- ROS 地址为 `ws://127.0.0.1:9090`。启动前确认 M1、M6 仲裁和 GUI、M5、M2 已就绪。M4 的 5 Hz 心跳不能替代 GUI 的 host_bridge。

## 今天在主力机上做的准备

如果 M4 与 rosbridge 共用主力机，准备好 Windows x64 上的 Python 3.13.x（本机验证为 3.13.14）、Git 和简体中文桌面 SAPI 语音。携带本地 M4 代码和整个 `M4-kit`。以 U 盘 E 盘为例，保留 `assets` 和 `wheels` 两个同级目录，在包含本版代码的仓库根目录运行以下两条命令。实际盘符不同就改第一行。主力机还没有这版代码时，可使用随包源码解压后的独立目录，无需覆盖组员的工作目录。

~~~powershell
& .\experiments\m4_speech\setup_host.ps1 -From 'E:\M4-kit\assets'
& .\experiments\m4_speech\rehearse_live.ps1 -DryRun
~~~

看到 `PASS offline setup` 和 `PASS mock_publisher dry-run` 后再进入彩排。安装时已经跑一次静默检查，第二条可单独复查。首次安装用本地离线包建环境并执行 pip check。已有环境只核对锁定版本，发现不一致即停。默认资产和解释器路径分别为 `C:\rescuebot_assets` 和 `C:\rescuebot_envs\m4\Scripts\python.exe`，不要将环境变量指向旧资产。若使用自定义 `-AssetsDir` 和 `-EnvDir`，后续运行需同步设置 `RESCUEBOT_ASSETS_DIR` 并用 `-Python` 指定解释器。

若 M4 留在笔记本上，现场由 M6 或 M1 负责将主力机 WSL 的 9090 端口开放到受信任的局域网。M4 不改主力机网络配置。笔记本运行下方彩排命令时，在启动命令末尾加 `-Url ws://<主力机局域网地址>:9090`，把尖括号及内容替换成实际地址。主程序与观察器共用此地址。不要同时在两台机器上启动 M4。静默检查不会测试网络连通性。

## 12/17 彩排清单

1. 预热单独跑一轮完整询问，不计入正式结果。复用 V01、V02 时，先和 M2、M6 确认同一位置能再次上报、目标已恢复为未访问，再检查本轮确有新的 `/hri/victim_audio_req`。只重启 M4 无法清除 [M2 的位置去重](../../ros2_ws/src/m2_vision_map/m2_vision_map/events.py#L71)或 [M6 的已访问记录](../../ros2_ws/src/m6_arbitrator/m6_arbitrator/arbitrator_core.py#L758)。没有新请求时记为未触发，不能记为语音超时。
2. 场景 D 让 M6 停稳发问，V01 和 V02 各 3 次，核对每次只有一条最终句、目标匹配、M5 回包、M6 退出交互和 GUI 台账。
3. 另开两轮，第一条分别加 `-Case missing`、`-Case lowsnr`，每轮只触发 V01 一次。预期分别为空文本超时、低信噪拒绝。样本目录独立，正式录音不改动。
4. 恢复普通模式，协调 M6 在仿真中断开 rosbridge 10 s 再恢复，核对 bridge_reconnect 后有 bridge_ready。断桥会影响 GUI 心跳，锁定后按 M6 流程人工复位。
5. 场景 E 加 `-Duplex ptt`。普通播报中按住 F8，先等约 0.5 s 再说急停口令，说完再等约 0.5 s 松键。重复 3 次，每次确认锁定并由 GUI 按流程复位。若未锁定，立即用 GUI 或手势，不要等待语音重试。单人 5 条原声各回放 5 次，前后各留 500 ms 命中 20/25，只留前半秒为 15/25，最短口令 A22 各格均未命中。此处模拟按键，不代表实机成功率。见[按键实验](../../experiments/m4_speech/results/ptt_window.md)。
6. 询问期间用 GUI 急停 1 次。检查音频中止、没有旧询问最终句。此时不依赖 F8。
7. 每轮按 Ctrl+C，再运行第二条汇总最近一次采集。多轮逐次汇总，避免只拿到最后一轮。
8. 演示优先用“请前往 X 区”，每条说完等待回应。原声严格匹配为 8/9，短句为 5/9，只有一位说话人。
9. 禁止用 `--duplex full` 演示。重拍场景 D 推荐同步重启 M4、M5、M6，并确认 GUI 心跳恢复。

## 如何读采集结果

- `C:\rescuebot_assets\m4_live\` 下每轮单独建目录。原始 m4 日志含本地转写，不进 Git。脚本自动取最近一轮，打印来源和汇总 CSV、MD 路径。
- 主力机模式另用只读连接订阅请求、最终句、任务及状态。observer.jsonl 只保留必要字段，不写文本、回复或求助线索。
- 可在第二条命令后追加指定的 M4 JSONL 路径、`--m6 文件路径`、`--gui 文件路径`。缺证据留空。GUI 实际入账需带会话或 trace_id、target_id 和 interaction_state 的独立记录。
- M4 耗时从收到请求到发布完成。M6 状态未带会话编号时按目标与顺序对齐。语音急停主值 lock_delta_ms 为本机首次观察到语音锁定的 observed_ms 减去发布完成的 published_ms，两者使用同一 Windows 时钟，含 M6 状态发布周期和桥接往返。缺本机观察时间就留空。cross_clock_delta_ms 使用 WSL 时间，只作参考。
- 看到台账更新指令仍需核对 GUI。重启复用编号时，已经发出的旧消息可能混入新会话。
- 若 `lock_match=asr_then_state`，本次配对只依据观察顺序。逐轮核对指令、复位和锁定记录，保留负时间差、跨轮或中途断连等异常。无法确认属于同一条指令时标为待核查，不据此声称语音急停达标。
- 遇到音频异常先恢复设备再重启。预热缓存失败会停止启动。M4 预算 11 s，给调度预留 100 ms，R1 验收线为 10.5 s。

## 本机静默检查

~~~powershell
& .\experiments\m4_speech\rehearse_live.ps1 -DryRun
& .\experiments\m4_speech\rehearse_offline.ps1
~~~

第一条检查此次采集入口。第二条用模拟声卡按 PCM 时长播放，检查正常、0 dB 机器声、缺录音三种结局及 M5、M6、GUI 台账逻辑。后者使用独立目录 `C:\rescuebot_assets_demo`，不连接 ROS。更多命令见 [实验说明](../../experiments/m4_speech/README.md)。

## 在来源笔记本上重新制作离线包

以下路径应为空，且位于 Git 工作区以外。请使用受信任的本机缓存，不从网络补包。只将 `M4-kit` 拷入 U 盘，不携带上级目录中的隔离环境、日志或原始录音。

~~~powershell
& .\experiments\m4_speech\pack_assets.ps1 -Dest 'E:\M4-kit\assets'
& 'C:\rescuebot_envs\m4\Scripts\python.exe' -B -X utf8 experiments/m4_speech/prepare_wheels.py --dest 'E:\M4-kit\wheels'
~~~

第一条只允许两个模型的 10 个必要文件、V01、V02 和 machine.wav。manifest.json 记录相对路径、字节数和 SHA-256。第二条从 pip 缓存收集锁定的 82 个 Windows 依赖并记录 SHA-256。清单用于发现损坏或缺项，来源须自行确认。两条均不打包源码，另带这版项目代码。部署验证记录见[实验记录](../../experiments/m4_speech/EVIDENCE.md)。
