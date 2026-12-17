# M4 语音模块交接与复核

李昊睿 · 第 16 组「废墟智援」 · 2026-12-16 韩国时间

分支 `feat/m4-speech` 已提交 [PR #10](https://github.com/DrFranc/RescueBot-HRI/pull/10)，提交时的 `origin/main` 为 `ec928ef204d596b5fa80d138555cc60d3a0588e3`。请 M1 或 M6 按[协作约定](../../COLLABORATION.md#L132)审核。最新公开 HEAD 见 [PR 提交列表](https://github.com/DrFranc/RescueBot-HRI/pull/10/commits)的最后一笔提交。

公开首笔提交 [af93868](https://github.com/DrFranc/RescueBot-HRI/commit/af93868b12f6d4cadd32297a8d05dda210f29afc) 与本地归档 `b92a03e` 的 Git 文件树均为 `27912c455d6c1dec4ac1b41257ff2ae4bef22273`。完整自检对应本地 `6f45709101291179f39254047c3740c372d2d7c2`，之后只归档了日志和文档。下文七项索引使用本地提交号。原始历史含本机用户路径，留在来源电脑上。后续开发请从公开分支接续，勿把原始历史合入公开分支。

## 先看这几项

- [运行及彩排](../../host_app/m4_speech/RUNNING.md)写明主力机准备和另用笔记本联机的步骤。原始模型和音频均放在 Git 之外。
- [数据与结论](EVIDENCE.md)并列给出原始失败与复测。时间差、模拟按键和连续回放没有经过真实主力机联调。不要把声卡写入、听感或 M6 锁定混为一个指标。
- 完整自检见[同步后记录](selfcheck/20261216_011207_premerge.txt)。12 个契约示例，M4 运行时 27、实验 73、M6 仲裁 14、M5 规则 13，共 127 个单元测试，8 个模拟场景。预检、模拟声卡、三种离线结局和静默采集也已运行。阶段日志开头的 HEAD 指各检查启动时的提交，当时尚未提交的改动随下一次提交保存。
- [分支审查](selfcheck/20261216_011348_prepush_audit.txt)记录归档前的本地历史检查。完整复现需要保留录音前脚本版本和原始对照日志的来源电脑。

[只读同步](selfcheck/20261216_011154_sync_readonly.txt)未发现基线更新。[解压后复测](selfcheck/20261216_011257_snapshot_dry.txt)在独立目录使用 Windows PowerShell 重新检查隔离环境并完成静默预演。用于现场的 M4-source-6f45709.zip 只包含演示代码、只读依赖和该提交的 M4 材料，不含 .git。请把压缩包解压到单独的本地目录，进入 RescueBot-M4，再按启动说明操作。压缩包模式下运行日志的提交字段可能为 unversioned，另记文件名和校验值。复核提交与历史应使用本地原仓库。

## 七项复核索引

**1 · 主力机部署**　`2e1d2a3`。[打包入口](pack_assets.ps1#L9)、[安装入口](setup_host.ps1#L22)、[复制和安装](deploy_assets.py#L81)、[桥接参数](live_capture.py#L86)、[PowerShell 地址](rehearse_live.ps1#L6)。[修前](selfcheck/20261216_010035_close3_before.txt)缺少安装和地址参数入口，[修后](selfcheck/20261216_010217_close3_after.txt)四项通过。[隔离安装](selfcheck/20261216_010255_close3_setup.txt)验证 82 个锁定版本和 13 个资产文件。[重复安装](selfcheck/20261216_010515_close3_recheck.txt)只读核对依赖，[自定义地址](selfcheck/20261216_010404_close3_lan_dry.txt)静默测试未连网。[阶段检查](selfcheck/20261216_010511_close3.txt)。

**2 · 急停时钟**　`18354b6`。[汇总逻辑](summarize_live.py#L172)和[偏移测试](test_live_summary.py#L101)。[修前](selfcheck/20261216_005139_close1_before.txt)偏移和缺失观察时间两例失败，[修后](selfcheck/20261216_005244_close1_after.txt)15 项汇总测试通过。模拟远端时钟偏移 ±5 s 时，主值均为 50 ms，参考值为 −4960 或 5040 ms。主值包含 M6 状态发布和桥接耗时，缺观察时间留空。不能当作实测制动时间。

**3 · 按键松开**　`18354b6`。[回放入口](run_ptt_window.py#L66)调用[生产松键逻辑](../../host_app/m4_speech/audio_io.py#L204)。修前缺实验入口，修后同一组日志内 3 项按键测试通过。5 条实录 × 12 种窗口 × 5 次重复，前后各留半秒为 20/25，A22 全部未命中。[矩阵](results/ptt_window.md) · [逐次结果](results/ptt_window.json) · [阶段检查](selfcheck/20261216_005310_close1.txt)。按键与声卡模拟，模型真实，单人单次采集。

**4 · 连续断句**　`43e28ab`。[修前](selfcheck/20261216_005644_close2_before.txt)缺连续动作表、主次说明和口径注释。[修后](selfcheck/20261216_005843_close2_after.txt)4 项通过。详见[连续主表](EVIDENCE.md#L31)和[44 段动作](results/B_continuous_actions.csv)。300 ms 产生 24 段，B10 和 B20 出现矛盾动作。800 ms 产生 20 段，B08 切分与 B19、B20 合并相抵。两档 B18 均漏掉句首导航动词，误作返航。窗口数据单列补充，不以删失判断漏检。

**5 · B04 差异**　`43e28ab`。原日志未记录送入识别器的完整缓冲。[复测探针](explain_continuous.py#L26)核对每段时序、状态和转写。[复测输出](selfcheck/20261216_005714_close2_replay.txt)显示相同 VAD 段，区间外采样 9280 与 16000，SNR 分别 2.163 与 5.513 dB。改变的是可用尾部长度，未改 3 dB 门限。

**6 · 预算说明**　`43e28ab`。[实验说明](README.md#L3)与[证据页](EVIDENCE.md#L9)均明示模拟用 11000 ms 硬预算，真实声卡按 10500 ms 验收。见问题 4 的前后检查及[阶段检查](selfcheck/20261216_005857_close2.txt)。[原判定逻辑](harness/check_victims.py#L114)未改。

**7 · 历史审查**　`6f45709`。[修前](selfcheck/20261216_010700_close4_before.txt)缺可复用的历史检查器，[修后](selfcheck/20261216_010908_close4_provenance.txt)4 项通过，包括删除后仍可检出。[审查脚本](prepush_audit.py#L152)逐个读取 Git 版本。[初扫](selfcheck/20261216_010751_close4_inventory.txt)命中朗读脚本，核对录音前文本后只扣除相同路径、内容和次数的原始提示行。含上下文补丁中本机完整用户名路径为 193 行，当前版本 0。详见[方法和局限](README.md#L69)与[阶段检查](selfcheck/20261216_010958_close4.txt)。

## 资产目录

以 `C:\rescuebot_assets` 为根。请勿把本地日志、音频、模型、环境或离线包加入 Git。

|目录|用途|
|---|---|
|`models`|本地语音识别与 VAD 模型|
|`victim_audio`|两条演示回应|
|`m4_noise`|机器声及模拟风噪|
|`m4_raw`、`m4_recordings`|原始录音、复核窗口与逐句样本|
|`m4_experiments`、`m4_logs`、`m4_live`|实验、声卡与采集日志，仅限本机|
|`m4_transfer\20261216_0100\M4-kit`|可拷走的离线包，含资产、依赖及代码快照|
|`m4_transfer\20261216_0100\isolated`|本机部署演练用的隔离环境与资产，不带到另一台机器|

## 只读复核

在已取得该分支的仓库根目录运行。下列命令不启动音频、ROS 或下载。用 `origin/feat/m4-speech` 区分本地缓存的公开分支与当前工作分支。离线时它反映上次同步的状态。

~~~powershell
git branch --show-current
git rev-parse HEAD origin/feat/m4-speech origin/main
git status --short --branch
git log --oneline origin/main..origin/feat/m4-speech
git diff --name-only origin/main...origin/feat/m4-speech
git diff --check origin/main...origin/feat/m4-speech
$py='C:\rescuebot_envs\m4\Scripts\python.exe'
& $py -B -X utf8 interfaces/validate_contract.py --self-test
Get-Content .\experiments\m4_speech\selfcheck\20261216_011207_premerge.txt -Tail 4
~~~

仅在保留原始历史的来源电脑上继续执行下列命令。第一条核对两个版本的文件内容，退出码 0 表示相同。公开仓库和离线包均不含本地历史或私人日志，无法独立复现整段历史检查。

~~~powershell
git diff --exit-code origin/feat/m4-speech HEAD
$env:RESCUEBOT_ASSETS_DIR='C:\rescuebot_assets'
& $py -B -X utf8 experiments/m4_speech/prepush_audit.py
~~~

## 12/17 需要验证什么

主力机真实端到端流程、断桥恢复、GUI 实际入账、语音到 M6 锁定、真实回声和真人听感均未用本次静默自检验证。每轮用 Ctrl+C 正常结束，紧接着汇总当轮结果。不要用部署时的静默采集替代现场证据。建议保留 800 ms 判停和现有噪声参考。请负责人选择同机或跨机部署，普通语音做辅助，急停优先 GUI 或手势。单人录音的重复试验不代表多人泛化。12/18 验收前以现场数据更新结论。
