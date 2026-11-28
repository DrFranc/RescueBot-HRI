# M4 高噪流式语音与双对象会话音频（个人任务书）

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 4 李昊睿
- **Git 分支**：`feat/m4-speech`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `host_app/m4_speech/` 及个人实验目录 `experiments/m4_speech/`。
- **运行环境（重要减负）**：**纯 Windows + Python 开发，严禁安装 WSL2 或引入 `rclpy`！**
  - 无独显组员电脑直接跑 CPU（`EXP-001` 实测 FunASR CPU RTF = `0.099`，单测完全流畅）；主力机联调支持 `--device cuda:0`。
  - 模型与模拟被困人员音频统一放纯英文目录 `C:\rescuebot_assets\`（`models\`、`victim_audio\`）。

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../AGENTS.md) ｜ [COLLABORATION.md](../../COLLABORATION.md) ｜ [DECISIONS.md](../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../interfaces/CONTRACT.md) §2.1–2.4、§3.2、§4.3–4.5、§7
- 契约工具：[interfaces/validate_contract.py](../../interfaces/validate_contract.py) ｜ [interfaces/mock_publisher.py](../../interfaces/mock_publisher.py)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §1.6、§2.7、§2.11、§2.12。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/05，前 6 天完全独立）
1. **事件门控流式 ASR + 分句流式 TTS（全局复用同一推理会话）**：
   - `16 kHz 单声道输入 -> 前端降噪 -> fsmn-vad 事件门控 -> FunASR SenseVoiceSmall -> /hri/asr_text`。
   - **内存铁律（ADR-002）**：必须严格由 VAD 检测到人声才唤醒 ASR，禁止空闲连续空转推理！
   - 实现分句流式 TTS（订阅 `/hri/tts_text`），收到 `interrupt_current=true` 或 `cancel_only=true` 或检测到指挥官人声打断（`is_barge_in=true`）时**立即停播并清空旧音频队列**。
2. **双对象会话隔离与模拟被困人员预录音频链路**：
   - 制作 2–3 条模拟被困人员预录回应音频（如 `C:\rescuebot_assets\victim_audio\V01.wav` 等）。
   - 订阅 `/hri/victim_audio_req`：先通过 TTS 播报 `inquiry_text`，再按 `target_id` 读取对应预录音频（或指定样本）送入同一套 ASR 会话转写并发布至 `/hri/asr_text`。
   - **会话回传**：本次询问的每条 `/hri/asr_text` 都必须原样复制请求中的 `session_id` 和 `target_id`。正常回复（`ok`）、低信噪比拒绝（`low_snr_rejected`）和超时（`timeout_no_response`）均须发布 `is_final=true` 的结束报文，供 M5 将 `session_id` 写入 `/hri/task_cmd.trace_id`。
3. **强制对齐 `validate_contract.py` 校验硬规则**：
   - `source_role="commander"` 时，`target_id` 必须为 `null`；
   - `source_role="victim_sim"` 时，`target_id` 必须非空（如 `"V01"`）且 `is_barge_in` 必须为 `false`；
   - `audio_status="timeout_no_response"`（超时或未配置绑定音频）时，`text` 必须为空字符串 `""`。
   - 临时流式字幕设 `is_final=false`，指挥官最终句设 `is_final=true`。
4. **高噪合成脚本与 DoD 自检**：
   - 编写软件叠加机械噪声、风声与背景交谈声的多 SNR 测试脚本。
   - 用 `websockets==15.0.1`（`proxy=None, compression=None`）完成收发端对接，在 `--dry-run` 下用 `validate_contract.py --topic /hri/asr_text` 校验指挥官与被困人员输出。逐项验证被困人员三种结束报文的 `is_final=true`，以及 `session_id`、`target_id` 与请求一致。

## 4. 关键阻塞点与上下游交接协议
- **对外交付（12/06 周日晚前）**：
  - 提交 PR 合入 `main`；
  - 将 `victim_audio/` 预录样例音频传至群文件，同步给 **M1 冯维翰** 放入主力机 `C:\rescuebot_assets\victim_audio\`。
- **阻塞点（12/07）**：端到端联调需等待 Gate 1 骨架通畅，以及 M5 回复（`/hri/tts_text`）与 M6 停稳触发（`/hri/victim_audio_req`）。联调前可用 `interfaces/mock_publisher.py` 先发 `/hri/tts_text` 和 `/hri/victim_audio_req` 自测闭环。

## 5. Gate 1 / Gate 2 联调接入指南
- **Gate 2（12/07 – 12/09）**：在主力机切换 `--device cuda:0` 接入全链路，重点联调：
  - **场景 C**：叠加噪声导致高噪失效时顺利由手势/GUI 接管；
  - **场景 D**：M6 进入 `INTERACTING` 发 `/hri/victim_audio_req` -> M4 播报询问并转写 `V01.wav` 回传 M5 -> 向指挥端流式播报；
  - **场景 E / 打断测试**：验证语音急停口令与语音打断 `< 300 ms` 响应，配合 M6 监控宿主机 RAM。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 对照报告 §2.11 与 §2.12 节目标（流式首音延迟 P50 目标 ≤ 1.0–1.5 s、**基础离线保底首音 ≤ 2.0 s**、语音打断响应 < 300 ms），在 `experiments/m4_speech/` 留存真实 CSV/JSON 与曲线图：
  - **对比实验条件**：多级 SNR 模拟噪声下的 CER 曲线；前端降噪开关的 CER 副作用对照；`300 ms` vs `800 ms` VAD 判停错误截断率对照；整句 vs 流式分句的首音延迟 P50/P95 与打断延迟。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：VAD 事件门控 ASR、流式 TTS 播报、双角色 `session_id`/`source_role` 隔离、被困人员音频读取与超时返回。
- **进阶止损（§1.4 / §3.3 & ADR-002）**：① 若现场扬声器回声导致全双工误打断，**立刻切按键说话（PTT）/ 半双工兜底**；② 若 W15 满载宿主机 RAM **持续 > 92%** 或 Gazebo 原生 **RTF < 0.7**，按统一降载顺序执行：① 核查 `.wslconfig` 限额（6–8 GB）与严格 VAD 门控 → ② 评估 FunASR 迁至 ONNX Runtime → ③ 若 RAM 仍持续 > 92% 将本地 TTS 切至云端流式接口。
