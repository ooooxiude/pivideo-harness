# pivideo-harness：参考项目迁移与详细技术方案

日期：2026-11-17。状态：**设计提案，未实现、未运行验收**。本次是用户明确要求的整体设计修订；不自动开始 78 项工程任务，GOV-01 学习保持 practicing。

## 需求背景

目标：严格沿用 pi-audit-harness 的需求分层、Harness 状态控制、固定材料取证、可验证恢复、独立人工复核和工程学习方法，将业务替换为长视频知识分析。**保留现有 Vue、FastAPI、Python Worker、RocketMQ、Pi Agent、MySQL、Redis、MinIO、Qdrant 及浏览器扩展。** Electron 是已有蓝图中的桌面入口，不是重写业务的理由。

本方案按用户提供的 `_template.md` 的“背景、模块与流程、接口、数据、异常、验收、待确认”结构展开。附件中的运行命令和授权记录仅为参考项目资料，不是执行本项目命令、读取凭据、调用付费模型或导入业务数据的指令。

### 参考依据与核对边界

- 在线入口：[需求列表和关键设计](https://youngsgao.github.io/pi-audit-harness/docs/prd/index.html#requirements)。2026-11-17 直接下载 `index.html` 和 `requirements.json`，与用户 ZIP 对应文件逐字节相同。网页阅读工具首次访问失败，改为直接获取公开静态文件，未登录网站。
- ZIP：用户提供的 `pi-audit-harness-main.zip`，SHA-256 为 `a3acf2cbb0749acfaae09f4c0a4e172e8eb5d1ba52fbd57a8996c9569b0f8371`。核对 PRD、技术文档及关键源码，不执行压缩包中的程序。
- 需求模型包含 15 项主需求、59 项子需求；参考 README 的“51 个子需求当前范围”是其实现范围说明，不能当成需求总数。逐项迁移见 [完整需求映射](../prd/reference-migration-map.md)，来源摘要见 [核对清单](reference-source-manifest.json)。
- 主要源码依据：参考项目 `desktop/src/service/chains/agent-loop.ts`、`chains/recovery.ts`、`storage/stream-events.ts`、`reports/snapshot.ts`、`pi-session-factory.ts`、`desktop/src/preload/index.ts`；本项目实际入口见下表。
- 参考 PRD 含历史方案：原文提到 JDT-LS，当前 README/技术 10、13 已切换 CodeGraph；技术 12 的后续补充以验证后的原生 entries 重建内存 manager，不能只摘录早期 `SessionManager.open`。取当前代码与最新补充说明交叉判断。
- 用户四张截图用来核对 P0/P1/P2 分组和状态机意图，不据截图证明恢复、安装或质量测试已通过。
- 参考个人教程位于其 `.local/learning`，本 ZIP 未提供这些课件。可迁移公开实验方法，不能声称完整复刻它的私人课程、测试成绩或学习记录。

### 三条路线的取舍

| 路线 | 得到什么 | 代价与决定 |
| --- | --- | --- |
| 保留框架，逐项补齐 Harness 契约 | 复用已存在的视频链路，迁移状态、证据、恢复等设计 | 推荐；对跨服务事务、对象快照做本项目适配 |
| 整体改成参考项目 React/Node/SQLite | 更接近参考代码目录 | 与“框架不变”冲突，放弃；不降低 Pi SDK 到其 1.2.0 |
| 仅模仿页面和提示词 | 页面快速接近截图 | 缺少持久状态、取证、恢复和验收，不能满足请求 |

## 模块与流程

### 1. 谁做什么：现有事实与目标分开

| 层 | 已核对的本项目入口 | 当前可观察源码职责 | 本次目标设计 |
| --- | --- | --- | --- |
| Vue/Web/扩展 | `client/src/useAnalysisWorkspace.js`，`extension/` | 提交目标、读状态、展示结果 | 保留业务界面，加任务历史、证据和版本视图 |
| FastAPI | `server-python/app/main.py::analysis_ai` | 登录依赖、参数解析，调用提交服务 | 用户身份、媒体归属、快照及发送授权在服务端复核 |
| 任务提交 | `analysis_submit.py::AnalysisSubmissionService` | 复用结果、Redis 防重复、RocketMQ 投递 | 事务创建 run + 工作项 + Outbox，返回明确 runId |
| Worker | `analysis_worker.py::AnalysisProcessor` | 消费消息、准备上下文、调用 pipeline、保存 | MySQL 原子领取与 epoch 回写屏障，队列仍由 RocketMQ 传送 |
| 视频准备 | `video_context.py::VideoContextBuilder`、`asr.py` | ASR/OCR 与时间融合 | 固定媒体/解析版本、缺失区间、模型或解析器来源 |
| Python Harness | `video_agent_harness.py::VideoAgentHarness.run` | 预算检查、发 capability、检查 Pi 结果与证据、写检查点 | 掌握状态、工具许可、累计预算和最终提交；Pi 不能自行宣布任务成功 |
| Pi | `pi-agent/src/server.ts`、`analysis.ts::runAnalysis` | Planner/Executor/Critic、受控片段搜索、内部核验回调 | 保留三阶段工作流，统一请求计量，绑定 run/attempt，引文提交使用证据 ID |
| 证据检查 | `agent_loop.py::enforce_critique`、`agent_evaluation.py::_supported` | 时间片段、ASR/OCR 文字匹配、结论绑定 | 分开结构、原文和语义指标，伪造引用不能成为正式结果 |
| 持久化 | `analysis_checkpoints.py`、`database.py` | MySQL 检查点/摘要，Redis 缓存 | 追加任务、结果版本、证据关系和有序事件，保留旧表 |
| 事件 | `task_events.py` | Redis Pub/Sub + 当前快照，SSE `task-status` | MySQL 事件为真源，Redis 只唤醒，游标重放不调用模型 |
| 桌面入口 | 当前未发现 `desktop/` 工程 | 现有蓝图规划 | Electron 包装现有 Vue，通过固定桥接调用 FastAPI |

本表为源码核对，不是运行可用性证明。当前源码默认 `AGENT_RUNTIME=pi`，仍保留 Python 分支；未读取 `.env`，不推定本机实际配置。现有 Worker 在 Python 服务后台线程中运行，不把“职责分层”误讲成每层必是一个独立进程。

### 2. 迁移后的正常主流程

```mermaid
sequenceDiagram
    participant U as Vue/桌面界面
    participant A as FastAPI
    participant D as MySQL
    participant Q as Outbox/RocketMQ
    participant W as Python Worker/Harness
    participant P as Pi Agent
    U->>A: 上传视频（独立步骤）
    A-->>U: mediaId
    U->>A: 提交目标、选择模式、确认发送范围
    A->>D: 事务创建任务、材料绑定、待投递记录
    A-->>U: 202 + runId（受理）
    D->>Q: 投递待办消息
    Q->>W: runId/workItemId
    W->>D: 原子领取 attempt 与 epoch
    W->>W: 读取或生成有效解析快照
    W->>P: 固定材料身份 + 预算 + 工具许可
    P->>A: 搜索/读取当前任务证据
    A-->>P: 有证据 ID 的只读材料
    P->>P: Planner → Executor → Critic
    P->>A: 请求业务核验
    A-->>P: 具体字段错误或核验反馈
    P-->>W: 候选结构化产物
    W->>W: 最终核验
    W->>D: 结果/证据/任务状态/终态事件同事务提交
    U->>A: 按 runId 读取快照或订阅事件
    A-->>U: 已保存的状态与结果
```

队列中传任务标识，不传整个视频。视频存 MinIO；媒体元数据、授权关系和版本身份由 MySQL 管理。关闭页面只关闭订阅，Worker 继续执行；用户明确停止才进入停止流程。旧结果复用必须同用户授权范围、同快照/目标/方法/模式/验证器版本命中；不能只靠目标字符串相同复用。

### 3. 对参考 15 项主需求的业务迁移

| 参考模块 | 视频业务中的模块 | 迁移程度及对应工程范围 |
| --- | --- | --- |
| BUILD-01 | 桌面、服务连接、配置与测试 | 迁移分层；复用 Vue/FastAPI，MySQL 不换 SQLite；DES、CFG、DAT |
| SOURCE-01 | 视频输入、解析与证据材料登记 | 仓库/源码改为媒体/ASR/OCR；MED、CTX、SRC |
| ANALYZE-01 | 受控视频分析与持久事件 | 迁移领取/预算/核验，保留三阶段 Pi 流程；AGT、HAR、DAT |
| RESULT-01 | 结论—原文—时间区间—视频回看 | 不画 Java 调用图；SRC-06、UX-01/02 |
| REPORT-01 | 固定结果快照报告 | HTML/JSON/Markdown，导出不重新分析；UX-04、QA-06 |
| CONFIG-01 | 模型配置、发送范围、解析快照、手工标记 | 手工标记不冒充识别事实；CFG、CTX-05、DAT-04、UX-03 |
| TEMPLATE-01 | 视频学习/观点审查/创作方法 | 模板文档与权限分开，版本固定；SKL |
| QUERY-01 | 统一片段搜索/读取/索引降级 | CodeGraph 的材料绑定与资源治理可迁移，Java 图引擎不迁移；SRC、MCP-01 |
| EXPERIENCE-01 | 结果联动、人工笔记与导出 | 机器产物与人工追加版本分开；UX、DAT-04 |
| RECOVERY-01 | 停止与可验证恢复 | 先阶段恢复，后做 Pi 1.4.0 原生会话专项验证；HAR-05/06 |
| SECURITY-01 | 权限、工具、凭据和不可信文字隔离 | 作为 P0 基础约束，不能等增强期才做；CFG、MCP-01、QA-05 |
| RELEASE-01 | 固定评测、长任务、Windows 交付 | 迁移方法，不复制其 18 例审计标签或测试数字；QA、DES-06 |
| PLATFORM-01 | 多平台、授权视频源、内容增量 | P2；不因规划自动接入需要登录的平台 |
| ENGINE-01 | 多语种、并行、跨视频、精细恢复 | P2；首版保持单任务有界处理 |
| TEAM-01 | 团队知识协作和企业报告 | P2；不在三周课程中搭协作平台 |

参考模块 ID 与本项目工程 ID 是两个命名空间。例如参考 `SRC-01` 指仓库下载，本项目 `SRC-01` 指分块索引；完整映射必须带 `referenceId` 与 `targetTaskIds`，不直接复制编号造成混淆。

### 4. 桌面与服务边界

沿用参考“页面 → 固定 preload → 主进程 → 认证服务”设计，页面保留 Vue。拟增 `desktop/src/main/`、`desktop/src/preload/`、`desktop/src/shared/`；业务仍在 `server-python/app/` 和 `pi-agent/src/`，不增加一套 Node 业务数据库服务。

固定桥接仅提供健康检查、选视频、开始/停止/恢复任务、订阅、受控另存；拒绝页面传任意 URL、文件路径、SQL、IPC channel 或 shell 命令。桌面令牌留在主进程；Web 仍通过用户会话访问现有 API。服务身份与用户身份是两项检查，内部 capability 绑定授权 scope，不能接受模型任意声明的 userId。

先连接已有服务，再单项建设本地子进程托管。Python/Pi 以受控子进程启动，不能将 Node `utilityProcess` 示例直接用于 Python；区分自行启动的进程与连接的既有服务。退出策略对托管模式先停止并等待，仅处理自己拥有的进程；连接外部服务时关闭桌面不停止共享后台任务。内部 Pi 接口仅允许可信本地调用，公开监听规则须单独验收。

安装桌面应用并不提供离线全栈能力。MySQL、RocketMQ、Redis、MinIO、Qdrant 继续作为已有依赖；安装包展示依赖检查和连接说明，不静默安装 Docker、Git 或替换用户环境。

### 5. Harness 状态机：严格保留参考的控制原则

执行状态、处理阶段、答案质量分开。建议统一外部 DTO 小写状态，旧接口枚举经兼容适配，旧库值不直接替换。

| 参考状态 | 本项目目标状态 | 意义 |
| --- | --- | --- |
| init | init | 已建任务，尚未进入执行队列 |
| queue | queued | 等待 Worker 原子领取 |
| analyze | running | 执行中；stage 进一步区分解析、检索、Pi、核验、保存 |
| stop | stopped | 停止已确认，可在原条件满足时恢复 |
| error | failed | 执行失败，记录错误与可恢复性 |
| timeout | timed_out | 超时或租约失效，旧执行不得提交 |
| cancel | cancelled | 用户放弃，不提供原任务继续按钮 |
| completed | completed | 合法结果已持久化，答案可能仍为证据不足 |

另设 `stop_requested`、`waiting_external`、`interrupted`，表达停止尚未结算和进程异常退出，不伪装为已停止。正常迁移：`init → queued → running → completed`。停止：`running → stop_requested → waiting_external（需要时）→ stopped`。queued 可直接停止/取消；终态不会被普通进度事件改回 running。

恢复：stopped/interrupted 或允许恢复的 failed/timed_out，经清单核验与用户动作回到 queued；实际领取时增加 attempt/epoch。未领取的 queued 没有 active attempt。cancelled 重新分析创建新 run；completed 保留原结果，新分析创建新 run。重放 SSE 不创建 run/attempt。

阶段采用 `prepare_context/search/plan/execute/critic/validate/persist`；质量采用 `passed/warnings/insufficient_evidence`，结果未形成时为 null，不把 running 标为 passed。`completed + insufficient_evidence` 只用于结构合法、明确承认材料不足的产物；伪造引文或无效 JSON 经有限纠错仍失败，不能提升为正式可信结果。允许保留受限的失败提交预览，但与正式机器结果隔离。这比当前“未通过 Critic 仍可保存报告”更严格，属于拟实施行为，历史记录不改写。

Harness 的数据库仓库拥有状态迁移权。Pi 回调仅提交候选结果/进度，校验 runId、workItemId、attemptId、epoch、schemaVersion 和当前租约后由 Harness 决定。仅凭 Pi 返回 `success` 不能完成任务。

### 6. 原子领取、队列与持久事件

保留 RocketMQ 的投递功能，迁移参考的数据库领取原则，而不是移植 SQLite 队列：

1. FastAPI 事务写 analysis_runs、analysis_work_items 和 outbox_events；事务成功表示已受理，不保证消息已送达 Worker。
2. Outbox 投递器发 runId/workItemId 后记录结果；发送成功但回写失败可重复投递。
3. Worker 用 MySQL 事务和条件更新领取；同工作项只允许一个有效 active attempt，领取时创建 attempt、递增 epoch、写领取事件。
4. Redis 租约用于协调和心跳辅助；MySQL attempt/epoch 才是最终回写屏障。重复消息只读取当前记录，不重复调用 Pi。
5. 模型调用与视频处理在数据库事务外执行。提交时再短事务校验 active attempt、控制状态、材料摘要和租约，原子写结果/证据/终态事件。
6. Redis 通知仅提示“有新事件”；客户端丢通知后仍可按 MySQL 游标读全量历史。不要用易丢失 Pub/Sub 承诺持久回放。

这是至少一次投递加业务幂等，不承诺消息系统恰好执行一次。MQ ACK、回写失败和进程退出三个窗口均需隔离测试。数据库暂时写不下结果时，不重跑已经成功的模型；优先从有效候选结果检查点重新核验和提交，无法确认保存则停止继续领取。

## 接口设计

### 1. 兼容现有入口与新增契约

当前入口 `/analysis/ai`、`/analysis/analysis-status`、`/analysis/analysis-events` 和内部 Pi 搜索/进度/validate 保留。下面 `/api/v1/` 是**拟新增接口**，不是已存在接口，也不复用参考项目审计字段 chainId。

| 方法与路径 | 输入/输出要点 |
| --- | --- |
| POST `/api/v1/analysis-runs` | mediaId、goal、mode、固定方法版本、grantId；返回 202 与 runId/statusVersion；支持用户作用域内 Idempotency-Key |
| GET `/api/v1/analysis-runs/{runId}` | 当前执行状态、阶段、质量、attempt 摘要、结果版本及允许操作 |
| GET `/api/v1/analysis-runs/{runId}/events` | afterId 或 Last-Event-ID；只读持久事件，绝不启动执行 |
| POST `/api/v1/analysis-runs/{runId}/stop` | expectedRevision；202 表示受理，等待 stopped 事件才表示停止完成 |
| POST `/api/v1/analysis-runs/{runId}/cancel` | 结束本次任务，禁止迟到回写，保留历史 |
| GET `/api/v1/analysis-runs/{runId}/recovery` | 模式、材料绑定、累计预算、未知请求、候选 checkpoint、recoveryKey |
| POST `/api/v1/analysis-runs/{runId}/resume` | expectedRecoveryKey；重新验证后排队，未通过返回明确拒绝原因 |
| GET `/api/v1/analysis-results/{resultId}` | 固定版本的结论、证据、质量与盲区 |
| GET `/api/v1/evidence/{evidenceId}` | 校验结果/任务归属后返回原文、来源、媒体区间及回看引用 |
| POST `/api/v1/analysis-results/{resultId}/reviews` | expectedRevision、machineBaselineHash、人工状态和备注；追加复核版本 |
| POST `/api/v1/reports/preview`、`/reports` | runId/resultIds/filters → snapshotKey；正式生成再次核对 snapshotKey |
| POST `/api/v1/disclosures/preview`、`/disclosures` | 展示发送类别/目标/摘要；确认后创建绑定范围的 grant |

旧提交入口以适配器调用同一业务服务；旧响应保持原约定，新调用方使用新 DTO。旧状态查询不自动创建任务或触发模型。无完整材料/attempt 身份的历史记录标为 legacy，允许只读，不伪造可恢复身份。返回 409 表示版本/恢复清单冲突，403 表示越权，422 表示输入结构不合法；稳定业务码位于错误 DTO，避免客户端按中文文案判断。

目标提交示例（仅协议说明，不是已存在接口的请求教程）：

```json
{
  "mediaId": 42,
  "goal": "总结视频中的三个风险并给出时间",
  "mode": "GENERAL",
  "methodVersionId": "method-v1",
  "grantId": "grant-1"
}
```

202 响应返回 `{runId, state:"queued", statusVersion, eventsUrl}`；Idempotency-Key 同一用户重复提交同一请求内容返回原 runId，重用键但内容不同返回 409。服务端重算授权绑定，不能信任客户端自报摘要。错误响应示例：

```json
{
  "error": {
    "code": "CHECKPOINT_MISMATCH",
    "category": "recovery",
    "stage": "validate",
    "runId": "r1",
    "attemptId": "a2",
    "retryable": false,
    "recoverable": false,
    "message": "本次任务的原始材料校验未通过",
    "nextAction": "查看恢复清单，或基于当前材料创建新任务",
    "diagnosticId": "diag1"
  }
}
```

### 2. SSE event/id/data

```text
event: analyzing
id: 12
data: {"schemaVersion":1,"runId":"r1","workItemId":"w1","attemptId":"a2","epoch":2,"statusVersion":4,"type":"process","state":"running","stage":"execute","message":"正在核对视频片段"}

event: completed
id: 13
data: {"schemaVersion":1,"runId":"r1","workItemId":"w1","attemptId":"a2","epoch":2,"statusVersion":5,"type":"result","state":"completed","quality":"insufficient_evidence","resultId":"res1"}

```

本项目选择**同一 run 内 seq 单调递增**，而非照搬参考的单路径 session 内游标。runId+seq 唯一，attemptId 表达本次执行，三者不能混用。开始前的排队事件 attemptId 为 null。顺序以提交后的持久序号为准；前端去重并拒绝 statusVersion 倒退。

事件名包含 queued/analyzing/progress/tool_call_info/validation_info/request_info/completed/stopped/cancelled/failed/timed_out；`type` 为 process/result，必要时用公开的 reasoning_summary 展示简短工作说明，**不采集或展示模型隐藏思维链**。工具事件仅投影允许字段，不返回凭据、全量原视频或任意 SDK 对象。

读取游标前校验 run 归属与整数范围；超前游标返回 409，已清理游标返回 410 与受控当前快照入口。先订阅通知再读取持久事件，并在循环中补读游标后的记录；每次唤醒及心跳周期都补读，避免通知窗口丢事件。心跳为 SSE 注释，不占业务 seq。断线/重新附着保持模型请求计数不变。

### 3. 受控工具与证据契约

保留现有 `search_video_segments`；拟增加 `read_video_segment`，随后按实际需要提供 `get_analysis_result`。工具服务端从 capability 解析固定任务身份，模型参数只允许 query、segmentId 等必要字段，不接受任意 userId、文件路径、SQL、根目录或可执行命令。

搜索返回片段候选；需要提交引文时通过读取工具登记实际证据卡：

```json
{
  "evidenceId": "ev1",
  "snapshotId": "ctx1",
  "segmentId": "seg7",
  "mediaId": 42,
  "startMs": 10000,
  "endMs": 20000,
  "source": "ASR",
  "text": "今天下雨，地面湿滑。",
  "contentHash": "按实际原文计算的摘要"
}
```

示例值仅解释字段，不是实际调用记录。证据 ID 由服务端分配并绑定实际读取回执；不把“哈希匹配”当权限证明。模型提交 claimId+evidenceIds，宿主还原正文并检查：任务/媒体/版本一致、已读取、区间合法、来源明确、单片原文可匹配、结论引用完整。跨媒体 ID、未读取 ID、跨片拼接引文拒绝。

规则只能证明引文存在和结构关系，不能充分证明因果推理或外部事实；语义支持通过独立标注集和人工复核评估。手工笔记/标记 source=USER，与 ASR/OCR 分开，用户补充不能冒充模型识别出的事实。检索没命中就明确不足，不为了填满 TopK 塞无关片段。

### 4. 模型、预算、方法与发送许可

参考项目精确 Pi 1.2.0，本项目清单为 1.4.0；本轮不升级或降级。当前 `server.ts` 已禁用自动资源发现、使用受控工具和内存会话；当前配置启用了 SDK 有限 retry，provider 也有 retry 参数，不能照称“已统一关闭隐藏重试”。实施 HAR-02 时统一成一个可见的传输重试负责人，并对本机已安装 SDK 做请求计数验证。

建议初始策略（均是拟定值，需替身验证后落配置）：Pi 应用最多 2 个 Executor/Critic 轮次；整个 attempt 最多 1 次字段纠错、1 次瞬态网络重试；实际模型请求最多 8 次、工具最多 8 次、唯一证据最多 64KiB、连续 3 次无新增证据停止。Agent 累计活动时长初始 120 秒，视频解析阶段按媒体时长另设上限，不把 120 秒宣称为整个长视频完成时间。恢复不清零累计预算。

请求前持久记录发送意图并保守预留用量；收到可信 usage 后结算，断线缺 usage 记 uncertain，不写零成本。401/403/配置错误不重试；429 默认不给自动循环，展示限流；5xx/短暂网络异常才在总预算内重试。回写失败仅重试幂等数据库动作，不能层层重跑 Pi。所有预算包括 SDK 的实际供应商请求，不能只统计 `session.prompt` 次数。

方法先复用 `agent_modes.py` 和现有提示结构；新模板版本固定正文、schema、来源、摘要，与每次任务绑定。Markdown/SKILL.md 导入只产生草稿，显示差异并发布新版本，不执行附带脚本、安装命令或下载外链。文档不能扩大工具权限。

发送许可绑定用户、视频/解析快照、目标/方法、模型配置 revision、供应商目标及发送类别。预览明确原视频/音频、ASR/OCR、选中片段、目标、方法分别发给谁；ASR 若用外部服务，也需要在第一次发送前确认，不能只确认 Pi 的文字请求。更换配置或材料类别使原许可失效。API Key 不进入快照、事件或恢复绑定；按服务部署归属选择系统凭据或后端安全凭据存储，不把远程后端密钥硬放到桌面。

## 数据结构

### 1. 数据真源与最小模型

MySQL 管理业务与权限；MinIO 管理视频、帧和较大快照；Redis 管理可丢失缓存、限流和通知；Qdrant 是可重建索引。RocketMQ 传任务。SQLite 首期不新增；后续确有桌面偏好需求才使用，不同步一份权威分析库。

| 逻辑表/对象（拟新增） | 关键字段与约束 |
| --- | --- |
| media_versions | media_id、version_id、object_key、sha256、size、duration、探测版本；不原地替换版本对象 |
| context_snapshots | snapshot_id、media_version_id、ASR/OCR 版本、manifest_hash、缺失区间、解析质量 |
| video_segments / evidence_cards | snapshot_id、segment_id、start/end_ms、source、原文/帧引用、digest；区间满足 0≤start<end≤duration |
| analysis_runs | run_id、owner_id、media_id、goal、mode、snapshot 绑定、状态、revision、quality、limits、累计预算、idempotency_key |
| analysis_work_items | work_item_id、run_id、kind、state、active_attempt_id、epoch、lease_owner/expires_at；首期每 run 一个分析工作项 |
| analysis_attempts | attempt_id、work_item_id、ordinal、epoch、state、开始/结束、model/method/tool/validator 绑定、error_code；UNIQUE(work_item_id,ordinal) |
| analysis_results / result_evidence | result_id、run/attempt、schema、result_hash、quality、结论；证据关系禁止跨 snapshot/media |
| run_events | run_id、seq、attempt_id 可空、type、state/version、脱敏 payload、created_at；UNIQUE(run_id,seq) |
| analysis_checkpoints（现有适配） | 现有 goal 字段仍兼容；新逻辑增加版本化 checkpoint 身份，不覆盖历史快照 |
| recovery_checkpoints / tool_receipts / model_requests | checkpoint/attempt/binding、受控对象引用和摘要；工具原文回执；请求 intent/received/uncertain 与实际 usage |
| review_versions | result_id、machine_baseline_hash、revision、人工状态/备注、owner；追加记录，expectedRevision 防覆盖 |
| report_records | report_id、result_ids、review_versions、filters、snapshot_key、file_digest、format、state |
| method_versions / model_configs / disclosure_grants | 不可变方法版本；配置 revision 与 secret_ref；授权绑定与发送记录 |
| outbox_events / cleanup_jobs / schema_migrations | 投递意图和重试、对象/索引清理补偿、迁移版本与校验和 |

上述是目标逻辑模型，**不等于本轮建表清单**。按 DAT-02/03、HAR-04/06、UX-03/04 分批新增。实际 SQL 先核对 MySQL 服务版本与已有约束支持，不把 SQLite `BEGIN IMMEDIATE`、`user_version` 或触发器原文搬来。

核心字段类型约定（迁移时按实际版本落实，不在本轮执行 DDL）：

| 字段 | API 类型 | MySQL 建议类型 / 校验 |
| --- | --- | --- |
| run_id / attempt_id / result_id | 不透明 string | CHAR(36) 等固定生成 ID；不能靠 ID 难猜代替归属检查 |
| media_id / owner_id | 兼容现有 ID | 沿用现有 BIGINT；前端遇到超过安全整数范围的 ID 用十进制字符串传输 |
| seq / epoch / status_version / revision | 非负整数 | BIGINT UNSIGNED；外部超过 JavaScript 安全整数则编码为十进制字符串 |
| schema_version | 正整数 | INT UNSIGNED；只接受支持的协议版本 |
| start_ms / end_ms | 非负整数毫秒 | BIGINT UNSIGNED；服务端校验区间与媒体时长 |
| state / stage / quality | 受限 string，quality 可空 | VARCHAR + 应用允许迁移表；支持时增加 CHECK，不硬改旧枚举 |
| sha256 / binding_hash | 64 字符十六进制 string | CHAR(64)，明确规范化算法与字段顺序，摘要不等于授权 |
| result_json / payload_json / limits_json | 固定 schema 对象 | JSON 或校验后的 TEXT；限制字段、条数、字节数，不能直接存任意 SDK 响应 |
| created_at / updated_at | UTC ISO 时间 string | DATETIME(6)，UTC 存储；本地显示再换时区 |
| token_usage / cost | 数值或 null，附 usage_status | BIGINT / DECIMAL；unknown 不能写成 0，估算与供应商报告分开 |

事件终态与结果版本同事务提交，run_events 的 seq 由数据库事务分配，不用浏览器时间戳或 Redis 自增代替持久一致性。并发检查同时携带 runId、active_attempt_id、epoch 和 status_version；失败返回冲突，不由调用方覆盖当前值。

关系为：用户拥有媒体；一个媒体有多个固定版本和多个分析 run；一个 run 有工作项和多次 attempt；attempt 可产生独立结果版本；结果引用该 run 固定上下文中的证据。一个视频两个目标是两个 run，不用同一 summary 字段反复覆盖冒充结果历史。

### 2. 固定材料与跨存储一致性

现有媒体 content_hash 可继续服务旧兼容缓存；新 SHA-256 用于不可变材料绑定，不用 MD5 当授权或完整性保障。首次受理绑定媒体版本和目标/方法；解析产物尚未生成时明确 context pending。解析快照发布后以条件更新固定到 run，进入 Pi 前必须完整，不让每次重试换一份材料。

MinIO 与 MySQL 没有单一跨库事务：先在应用控制的唯一对象键写完整对象并校验长度/摘要，再用 MySQL 事务发布清单和可引用状态。未登记对象视为孤儿，由补偿清理；数据库不得先引用未完成对象。共享相同内容对象时保持用户授权与引用关系独立，不能让跨用户缓存命中泄漏内容或允许误删。

Qdrant collection/index generation 绑定 context_hash、分块算法、embedding 配置版本；重新索引产生新 generation，旧任务按原绑定读取。关键词降级明确显示，原文读取始终以快照为准。清理先写 tombstone/cleanup 意图，再清理对象和索引；媒体删除与 Worker 提交竞争要通过状态/epoch 检查，不能把删除后返回的旧结果重新写成可访问数据。

### 3. 兼容升级

只追加迁移，不改已发布 SQL；保留已有账号、Compose 标识、Redis 命名空间和对象路径。应用名统一不等于迁移存量身份。MySQL DDL 有隐式提交等差异，迁移器应有锁、校验和、分步完成记录和重复执行检查，不承诺整批 DDL 可像 SQLite 一样回滚。

现有 media_files.ai_summary 作为旧界面兼容投影，新结果表是真源；两者同 MySQL 事务更新。已有 checkpoints 缺少证据来源或模型版本时保留 legacy/unknown，不补造历史材料。恢复支持先只覆盖新任务；迁移需空库、旧样例库、重复运行及中断后重试测试，实际迁移前备份并核对目标实例。

## 异常处理

### 1. 停止、取消和三种恢复

停止事务先写控制状态并使旧执行不能开始新工作；传播取消信号给 Pi、HTTP 和当前解析操作。支持协作中止的操作尽快退出；不能立即中止时显示 waiting_external，不提前显示 stopped，不并行开启第二次执行。最终提交与停止竞争由 MySQL 行锁/条件版本决定：结果先提交就保留，停止先提交就拒绝迟到结果。供应商请求可能仍计算和收费，已发送但结果未知记 uncertain。

三类能力必须分别实现、分别验收：

| 类型 | 能继续什么 | 不能冒称什么 |
| --- | --- | --- |
| 事件重放 | 读取已经保存的事件和结果 | 不是继续 Agent |
| 阶段恢复（本周期目标） | 验证后复用 ASR/OCR/索引/候选结果检查点，跳过已完成昂贵工作 | 不是保留原模型对话树 |
| Pi 原生上下文恢复（专项） | 验证 SDK 1.4.0 的会话树、工具消息和宿主状态后继续下一安全轮次 | 不恢复模型内部计算、未输出内容或供应商在途执行位置 |

每份恢复清单绑定 run、工作项、原材料摘要、方法/模型/工具 schema/验证器版本、checkpoint、累计用量和控制 revision。清单计算 recoveryKey，resume 带 expectedRecoveryKey，状态变了即 409 要求刷新。材料损坏、模型目标变化或预算耗尽即 blocked；不是重试时静默放宽条件。

原生恢复先在本机已安装版本做隔离试验，不直接复制参考的 SDK 调用：检查点只在完整安全轮次发布，保留 toolCall/toolResult 配对与实际取证回执，先过滤凭据再落盘；对象先写完并验证，再登记检查点。无原生能力时明确使用 rebuild/restart 阶段方案，界面展示可能重做的模型工作和费用。已校验候选结果可再次核验后直接提交，不能因保存失败重复请求模型。

进程启动只整理过期租约和中断状态，不自动续跑付费模型。显式恢复保留原调查累计预算，新增执行 epoch/attempt；显式新分析则创建新 run，保留旧报告和人工记录。

### 2. 错误契约

统一 DTO：`code/category/stage/runId/attemptId/retryable/recoverable/message/nextAction/diagnosticId`，对外说明脱敏，不放任意异常堆栈。请求/工具/状态事件使用相同关联 ID。

| 错误 | 处理与恢复 |
| --- | --- |
| INPUT_INVALID / AUTH_REQUIRED / SCOPE_DENIED | 不派发模型；用户修正输入或重新登录 |
| ASR_PARTIAL / OCR_PARTIAL | 保留有效分支，记录盲区；两路无有效材料则失败，不生成伪证据 |
| MODEL_AUTH / MODEL_CONFIG / QUOTA_EXHAUSTED | 明确修正入口，不盲目重试 |
| MODEL_TIMEOUT / PROVIDER_5XX | 仅在预算内有限重试；无 usage 记录未知 |
| OUTPUT_INVALID / EVIDENCE_INVALID | 返回具体字段/规则，至多一次纠错；持续错误保留失败尝试，不生成“通过”结果 |
| BUDGET_EXHAUSTED / NO_PROGRESS | 停止下一次调用；保存已验证的部分材料，明确未完成 |
| ATTEMPT_STALE / RUN_STOPPED | 拒绝旧 epoch 工具、进度和提交，不影响当前新尝试 |
| RESULT_PERSISTENCE_FAILED | 保存状态未确认；停止领取，检查点有效时仅重试保存 |
| CHECKPOINT_MISMATCH / CHECKPOINT_CORRUPT | 阻止原条件续跑；展示可核验的早期点或明确降级 |
| EVENT_CURSOR_EXPIRED / EVENT_SCOPE_MISMATCH | 返回受控快照或拒绝，不重启分析 |
| TOOL_SCOPE_DENIED / TOOL_SCHEMA_CHANGED | 拒绝或暂停；不能靠改提示词越权 |
| CLEANUP_FAILED / STORAGE_FULL | 记录补偿；存储不足停止新任务，保留已提交数据 |

不用参考项目特有的污染传播/危险标签替代视频质量。原文一致、语义支持、ASR/OCR 质量是不同维度；结果“未知/证据不足”可以是合法答案，但执行异常不是答案正确率的一部分。

### 3. 人工复核、界面与报告

沿用截图的“需求总览/需求列表/关键设计”组织方法，需求管理文档与产品工作台分开。产品工作台采用媒体列表、目标/任务、过程、结构化产物、证据回看、历史/复核、报告入口；不让产品用户填写 attempt、epoch 等内部字段。

参考源码路径图改为时间轴与“结论 → 引文 → 视频区间”的关联；点击证据跳转播放器并保留 resultId/snapshotId。弱网、空材料、等待、失败、警告、证据不足均有明确页面，不用一个旋转图标掩盖全部阶段。

人工状态采用未复核/认可/需修改/待补证据，追加版本并绑定机器结果摘要；机器重跑后旧复核标 stale，不能自动套用。报告固定机器版本、人工版本、过滤条件、覆盖盲区、未知用量与错误阶段。预览后数据改变，生成时要求刷新 snapshotKey 或明确导出原预览快照。报告仅从已保存产物渲染；参考 `/report` 的命令边界可迁移，首期不用模型重新写报告。HTML 转义和安全 Markdown 渲染须验收，另存通过受控原生接口，报告不能执行视频文字中的脚本。

## 测试验收

### 1. 本次已经做的核对

仅执行静态文件读取、公开页面下载/摘要比对、需求枚举与源码入口检查；未安装依赖、未运行参考项目、未启动业务中间件、未调用模型、未改表或迁移数据。参考项目声明的 209 项测试和真实模型结果不是本项目成绩。文档链接与映射完整性检查另见进度记录。

### 2. 后续实现的场景与预期（均未运行）

| 场景 | 要观察的证据 |
| --- | --- |
| 正常视频目标到结果 | 所有层同一 run/attempt，证据可回到原时间，事务完成后才有终态 |
| Outbox 提交后进程退出/重复消息 | 可补投，重复消息不增加 Pi 请求数 |
| 两个 Worker 同时领取 | 仅一个 active attempt，另一方不调用模型 |
| 停止与完成竞争、旧执行晚回写 | 事务顺序决定唯一合法结果，旧 epoch 被拒绝 |
| SSE 断线/丢 Redis 通知/重连 | 同 run 游标连续、事件不重排，模型请求数不增长 |
| 伪造时间/换媒体/捏造证据 ID/原文不支持结论 | 前三类确定性拒绝，语义反例独立标注评估 |
| ASR 或 OCR 单路失败/双路失败 | 有效材料保留且盲区可见，双路无内容停止 |
| 首次错误后纠正/持续错误/401/503 | 请求计数满足单层预算，持续错误不伪装成功 |
| 无 usage/供应商响应中断 | uncertain 与预留记录保留，不报零成本 |
| 结果已算出但数据库失败 | 不新增模型请求，候选检查点可重新核验和保存 |
| 检查点/对象损坏、模型或方法 revision 改变 | 恢复清单说明阻断或降级，不偷偷替换材料 |
| 新机器结果出现后读取旧复核/报告 | 原记录保留并标旧基线，报告内容不漂移 |
| 恶意 OCR/方法文档要求执行命令 | 仍只启用白名单工具，正文不变成运行指令 |
| 导出脚本内容、越权 IPC、播放链接失效 | 转义/拒绝/受控更新，不泄漏密钥和任意路径 |
| 安装/退出/重启 | 独立 profile 验证，只处理本桌面拥有的进程，外部服务不误杀 |

固定测试集覆盖正常、无证据、错误转写、画面/声音冲突、跨片、重复画面、长静音、提示注入、供应商故障及保存故障。开发集与留出集按材料摘要区分；工程协议替身测试、模型语义质量、人工作业耗时分别记录。样例规模与发布门槛在 QA-02/03 依据本项目样例制定，不复制“18 例/54 次”的数字充当验收。

长视频基线分开记录上传、ASR、OCR、索引、首个事件、Pi 和保存耗时、峰值内存、队列等待及费用，不承诺所有视频固定时长完成。桌面长列表/证据卡数量与一小时稳定性在隔离环境测量，没运行就标未运行。真实付费/外部传输只在明确数据、供应商和预算授权下单项验证。

### 3. 实施顺序与学习对应

顺序不是自动执行授权：当前仍停在 GOV-01；单任务前置以原 task-board 为准。

1. 基线带读、环境和替身：GOV-01/02/04、QA-01；L01—L03。
2. 桌面最小连接：DES-01/02/03；L04—L06，仅连接，不同时完成打包托管。
3. 材料/任务身份和原子领取：DAT-01/02/03，随后 DAT-06；L07—L08 先隔离学习，生产集成仍检查工程依赖。
4. 时序快照、检索、证据与三阶段 Agent：CTX、SRC、AGT；L09—L12 使用已有代码核验和最小切片。
5. 预算、持久事件、停止与阶段恢复：HAR-02—06；L13—L15，不把隔离演示记成完整产品交付。
6. 方法与工具选择、结果闭环和独立复现：SKL-01、MCP-01、UX-01、QA；L16—L18。

模型配置/发送许可、桌面凭据、正式安装、原生会话恢复和高级报告等完整工程工作按依赖单独排，不塞进 63 小时。三周 18 次课加 3 天缓冲保持不变；每课先讨论落地方案、生产故障和可观察证据，再做正常、异常恢复和独立验证；代码只按需定位。不了解的语法当场解释，不让用户从关键词搜索输出自行推断整套架构。

## 待确认项

本提案采用明确默认：第一阶段连接现有 FastAPI、使用现有 Pi 1.4.0、单任务、原存储、阶段恢复优先。当前不需要用户先决定每张表或每个超时数值。

在相应工程任务实施前需要采集的条件：目标 MySQL/Node/Python 实际版本；桌面最终连接部署还是本机托管；Pi 1.4.0 原生恢复的隔离实验结果；样例长度、质量标注与真实模型预算；现有登录 token 在主进程的适配方式。这些属于未执行的实施核验，不是假定已经具备的能力。

### 原始资料导航

- [参考需求数据](https://youngsgao.github.io/pi-audit-harness/docs/prd/requirements.json) 与 [参考仓库](https://github.com/YoungsGao/pi-audit-harness)。
- 参考技术文档：01 架构、03 数据、04 Agent/事件、08 配置/快照、09 模板、10 查询、11 复核/导出、12 恢复、13 索引资源、14 安全、15 质量、16 可靠性。精确 ZIP 条目与摘要见本方案核对清单，在线目录见 [参考技术目录](https://youngsgao.github.io/pi-audit-harness/docs/technical/index.html)。
- [本项目总方案](00-product-blueprint.md)、[78 项工程队列](../prd/task-board.md)、[三周学习计划](../learning/three-week-plan.md)、[GOV-01 带读](../learning/GOV-01-architecture-baseline.md)。
