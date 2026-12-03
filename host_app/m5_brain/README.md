# M5 救援任务大脑、SOP RAG 与双对象会话管理（个人任务书）

## 1. 模块身份、运行环境与目录边界
- **负责人**：成员 5 刘芷仪
- **Git 分支**：`feat/m5-brain`（禁止直推 `main`）
- **写权限边界**：仅允许修改 `host_app/m5_brain/` 及个人实验目录 `experiments/m5_brain/`。
- **运行环境（重要减负）**：**纯 Windows + Python 开发，严禁安装 WSL2 或引入 `rclpy`！**
- **密钥与资产红线**：
  - 云端 OpenAI 兼容 LLM 的 API Key **只能放在本机 `host_app/m5_brain/.env`（已被 `.gitignore` 屏蔽），严禁写死在代码里或提交到 Git！**
  - 民用应急 SOP 知识库文件与索引放 `C:\rescuebot_assets\sop_kb\`（`$env:RESCUEBOT_ASSETS_DIR`）。

## 2. 必读上游文档与接口引用
- 必读：[AGENTS.md](../../AGENTS.md) ｜ [COLLABORATION.md](../../COLLABORATION.md) ｜ [DECISIONS.md](../../DECISIONS.md)
- 接口契约：[interfaces/CONTRACT.md](../../interfaces/CONTRACT.md) §2.1–2.4、§3.2、§4.3–4.6、§6、§7 ｜ 共享区域文件：[interfaces/zones.json](../../interfaces/zones.json)
- 契约工具：[interfaces/validate_contract.py](../../interfaces/validate_contract.py)
- 方案细则：若本地工作区存在 `docs/01_产品设计技术方案与研发计划报告.md`，同步查阅 §1.6、§2.8、§2.11、§2.12。

## 3. 阶段 1：独立开发任务清单与 DoD（11/30 – 12/03）
1. **LLM Tool Calling + 双层强校验器 + 本地断网兜底**：
   - 接入云端 LLM JSON Schema Tool Calling，工具集严格限定为高层操作：`navigate_to`、`start_patrol`、`pause`、`resume`、`return_home`、`query_status`、`query_sop`、`update_victim_record`、`reject`。
   - **双层强校验**：① Schema 类型与枚举校验；② 业务层读取 `interfaces/zones.json` 做区域别名解析与地图 `bounds_xy` 越界/可达性校验（缺参追问，越界或非法请求输出 `action="reject"` 或 `validated=false`）。
   - **安全铁律**：严禁 LLM 直接输出底层速度，且 `task_cmd` 严禁用于解除 L0 `ESTOP`。
   - 实现**断网 / API 超时本地高频关键词规则兜底**（保证断网下基础导航与急停/暂停/返航仍可用）。
2. **民用应急 SOP 混合检索 RAG 与任务记忆**：
   - 基于公开民用应急资料构建向量 + 关键词混合检索库，并在 `sop_citations` 与 `reply_text` 强制标注出处（显式声明仅作辅助参考，不作医疗诊断）。
   - 维护任务记忆表（已探查区域、`V01`/`H01` 台账与历史事件），支撑“去刚才发现人员的位置”等跨轮指代消解。
3. **双对象会话隔离与模拟被困人员线索解析**：
   - 订阅 `/hri/asr_text` 时严格检查：**`is_final=false` 绝对忽略（不触发任何 LLM/工具调用）**；
   - **`source_role="victim_sim"` 严禁触发任何运动或导航动作**，仅解析自报求助线索更新目标台账，并发布 `/hri/task_cmd(action="update_victim_record")` 通知 M6 结束 `INTERACTING` 与同步 GUI 台账，同时生成向指挥官汇报的 `/hri/tts_text`；收到 `audio_status="timeout_no_response"` 或 `audio_status="low_snr_rejected"`（低信噪比拒绝）及低置信度识别时，一律记为“未检测到有效回应 / 待核查”（`interaction_state="no_response"`，`clues=[]`），严禁推断生命体征。
4. **强制对齐 `validate_contract.py` 校验硬规则**：
   - **角色与动作强绑定**（完整示例见 `CONTRACT.md` §4.6）：
     - `action="update_victim_record"` 时，`source_role` **必须为 `"victim_sim"`**，`trace_id` **必须回传本次 `/hri/victim_audio_req` 的 `session_id`**，`params.target_id` 为非空字符串，`params.clues` 为字符串数组（`string[]`，无有效线索传 `[]`），`params.interaction_state` 仅允许终态 `"responded"` 或 `"no_response"`；
     - 其余全部动作（`navigate_to` / `start_patrol` / `pause` / `resume` / `return_home` / `query_status` / `query_sop` / `reject`）`source_role` **必须为 `"commander"`**；其中 `navigate_to` 的 `params` 必含 `zone_id` 或 `goal_xy`（2 维 `[x, y]` 或 3 维 `[x, y, yaw]` 有限数值数组），`start_patrol` 的 `params` 必含 `zones`（字符串数组）。
   - 注：校验器允许 `validated=false` 用于记录被拒/查询类报文；运动指令的 `validated` 与 UTC Epoch `ttl_ms` 过期拦截由 M6 在运行时严格兜底执行。
5. **保留 CLI 文本调试模式与 DoD 自检**：
   - 提供 `--cli-text` 模式（直接键盘输入指挥官指令或注入模拟 JSON），方便 Gate 1 在无语音情况下直接联调。
   - 用 `python -X utf8 interfaces/validate_contract.py --topic /hri/task_cmd` 校验全部动作输出。

## 4. 关键阻塞点与上下游交接协议
- **阻塞 B2（12/02 前）**：初期先用 [interfaces/zones.json](../../interfaces/zones.json) 中的占位坐标开发校验器（**不要硬编码区域坐标！**）。
- **破阻接收（12/02 周三晚）**：从 **M1 冯维翰** 接收更新后的实测 `interfaces/zones.json`，`git pull` 后验证新区域别名与地图边界自动生效。
- **对外交付（12/04 周五前）**：提交 PR 合入 `main`（含 `websockets` 客户端连接 `ws://127.0.0.1:9090`，`proxy=None, compression=None`，及 `--cli-text` 模式），准备 Gate 1 联调。

## 5. Gate 1 / Gate 2 联调接入指南
- **Gate 1（12/05 – 12/06）**：在主力机用 `--cli-text` 键盘输入自然语言指令，测试经校验后发 `/hri/task_cmd` 驱动 `M6 + M1` 巡检与返航，并验证 L0 急停期间任务大脑无法解锁机器人（场景 E）。
- **Gate 2（12/07 – 12/09）**：切为订阅真实 `/hri/asr_text` 与 `/hazard/detections`，跑通场景 D 双对象询问、SOP 播报与目标台账更新。

## 6. W15 独立消融对比实验与个人报告交付（12/10 – 12/13）
- 对照报告 §2.11 与 §2.12 节目标（30–50 条测试集任务成功率 ≥ 85%、非法参数拦截率 **100%**），在 `experiments/m5_brain/` 留存真实评测脚本、测试集与实测表：
  - **对比实验条件**：构造 30–50 条含正常指令、缺参歧义、越界坐标、非法动作的测试集；对比混合检索 RAG vs 单路检索；对比断网规则兜底表现。
  - **量化指标**：意图/槽位准确率、任务成功率、非法参数拦截率、RAG 召回率与来源标注准确率。

## 7. 基础保底交付 vs. 进阶可裁剪止损线
- **基础保底（必做）**：单步/多区域航点 JSON Schema + 双层校验、混合检索 SOP、跨轮目标指代、模拟被困人员单轮线索提取、断网关键词兜底。
- **进阶止损（§1.4）**：多步骤复杂自动重规划与多轮动态追问作为进阶扩展，不阻塞主闭环验收。

## 8. 本地实现与运行（阶段 1）

在仓库根目录、Windows Python 环境运行：

```powershell
python host_app/m5_brain/main.py --cli-text
python -m unittest discover -s experiments/m5_brain -v
python -X utf8 interfaces/validate_contract.py --self-test
```

CLI 可输入「去东侧A区」「巡检A区和B区」「暂停」「返航」等指挥官文本；也可输入一整行 `/hri/asr_text` JSON。模拟被困人员前，先输入 `{"kind":"inquiry","session_id":"vic-V01-01","target_id":"V01"}` 绑定本次询问，再输入同一 `session_id` 的最终 ASR JSON。每条输出均调用共享契约校验器。

Gate 1 使用 `python host_app/m5_brain/main.py --bridge`；需在 Windows Python 中安装 `websockets`，并由 M6 启动本机 `ws://127.0.0.1:9090` rosbridge。客户端显式设置 `proxy=None, compression=None`。当前离线 CLI 不需要 API Key；若启用云端 Tool Calling，将 `.env.example` 复制为同目录 `.env`，填入 `RESCUEBOT_API_KEY`、`RESCUEBOT_MODEL` 与服务地址。密钥不得提交。断网或 API 超时时回退到本地高频关键词规则。

SOP 文本 `.txt` / `.md` 放在 `%RESCUEBOT_ASSETS_DIR%\sop_kb\`（默认 `C:\rescuebot_assets\sop_kb\`）。本地检索使用稀疏文本向量相似度和关键词命中混合排序，回复附文件段落出处。未提供语料时只会提示人工核查，不能报告 RAG 效果。

模块内 `sop_seed/` 包含两份来自应急管理部门公开科普页面的**简短转述**，供无外部资产时演示出处标注；正式 RAG 评测仍需团队审定语料，并保留原始来源和实测记录。

`RESCUEBOT_MIN_ASR_CONFIDENCE=0.5` 是**待团队审定的暂定实现参数**，只用于本地低置信度分支演练；第 15 周评测前必须冻结口径，不得为通过测试临时调整。`interfaces/zones.json` 已从 2026-12-03 收到的新版仓库 ZIP 同步为 M1 实测坐标；本模块每条指令都会重新读取，后续更新无需修改 M5 代码。
