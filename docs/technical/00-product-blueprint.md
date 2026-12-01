# pivideo-harness 桌面产品与渐进建设方案

日期：2026-11-15。当前为设计规划；本轮不安装桌面依赖、不启动付费实验、不更改数据库。

2026-11-17 补充：按用户新提供的参考项目 ZIP、需求页、技术模板和截图，增加 [详细迁移方案](01-reference-migration-design.md)、[15 项主需求/59 项子需求映射](../prd/reference-migration-map.md) 和 [技术导航](README.md)。保留本蓝图框架与原有 78 项工程编号；详细方案补充状态机、事务/事件、证据 ID、恢复和版本契约，不代表批量实施或验收完成。

同日按用户明确格式要求重整：技术路线现拆为 [01—16 专题](README.md)，每篇严格采用需求背景、模块与流程、接口设计、数据结构、异常处理、测试验收、待确认项七个二级章节；技术模板亦只保留这七章。原总体方案与迁移详案保留作为背景，不替代逐篇学习。

学习时间约束：用户要求三周以内，每天可投入 3 小时以上。以 [21 天、63 小时学习计划](../learning/three-week-plan.md) 为本周期执行范围；本方案及 78 项是完整产品方向，三周课程只做明确的最小切片，不代表全部上线交付。

## 1. 与参考项目保持一致的设计原则

本轮已读取参考仓库公开的架构、数据模型、事件协议、配置授权、模板、任务恢复、质量与可靠性说明。参考并不意味着把 Java 源码审计的实体和工具照搬成视频功能。

| 参考依据 | 采用的原则 | 本项目的映射 |
| --- | --- | --- |
| [01 架构](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/01.项目架构与运行.md) | 桌面页面、固定桥接、主进程、业务服务分工 | Vue 页面、preload、Electron 主进程、现有 FastAPI/Pi；页面不接触系统凭据与任意命令 |
| [03 数据](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/03.数据模型与持久化.md) | 工作项、尝试、事件、机器结果和人工记录分开 | 视频分析工作项、attempt、持久事件、结果版本与人工笔记分别建模 |
| [04 事件](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/04.Agent分析与事件协议.md) | 有界工具循环，事件补发不触发分析 | 断线只读取已保存事件；恢复执行是独立动作 |
| [08 授权](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/08.配置授权快照与手工调查.md) | 输入快照、发送范围和模型配置绑定 | 固定视频摘要、转写/OCR、模型及方法版本，展示发送内容种类 |
| [09 模板](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/09.审计知识模板与项目审查配置.md) | 知识文档与可执行权限分开 | Skill 提供方法；Harness 决定可调用工具，导入文档不执行脚本 |
| [12 恢复](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/12.任务停止与可验证会话恢复.md) | 停止屏障、版本校验、累计预算 | 取消阻止旧 attempt 回写；恢复先核对证据与预算，不从零无限重跑 |
| [07 进度](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/07.实现进度与验收.md)、[16 纠错](https://github.com/YoungsGao/pi-audit-harness/blob/main/docs/technical/16.真实模型输出可靠性与工程纠错.md) | 保留初始失败、分开真实与替身测试、交付学习实验 | 每个子任务都有验收记录、相关实操与人工学习状态 |

公开文档说明参考项目的个人教程位于本地排除目录，无法直接读取。本项目的教程、练习与任务管理是依据公开方法和用户要求重新设计；不声称复现了未公开课程，也不声称参考项目已实现本文新增的 MCP 功能。

## 2. 推荐架构与备选方案

采用 **Electron + 现有 Vue + FastAPI Harness + Pi**，Windows x64 首验收；维护现有服务端数据真源。这样既遵循参考项目的进程边界，也能逐项学习现有项目。

备选一是只包装远程网页：接入快，但不足以学习和实现本机服务生命周期、文件入口与受控桥接。备选二是把 Python、MySQL 等立即换成纯 Node/SQLite：更接近参考项目具体选型，但迁移面过大，会同时丢失已有能力的可靠基线。均不作为首期路线。

```mermaid
flowchart LR
  UI[桌面 Vue 页面] --> PRE[固定 preload 方法]
  PRE --> MAIN[Electron 主进程]
  MAIN --> API[FastAPI Harness]
  WEB[现有 Web / 浏览器扩展] --> API
  API --> PI[Pi 有界分析循环]
  PI --> GATE[受控业务工具网关]
  GATE --> VIDEO[检索 / 原文 / 帧 / 结果]
  GATE -.可选协议适配.-> MCP[按需 MCP Client]
  MCP --> EXT[已启用的 MCP Server]
  API --> DATA[MySQL / Redis / MinIO / Qdrant]
  MAIN --> PREF[桌面偏好 SQLite / 系统凭据]
  SK[版本化分析方法与 Skill] --> PI
```

桌面主进程转发固定业务请求，不能成为任意 HTTP 代理。Token 不向渲染层返回；本地服务认证与用户身份分别验证。网络断开不能凭本地缓存继续授予服务端权限。

### 分阶段桌面能力

1. 可启动的桌面壳与导航，使用已有 Vue 组件或最小入口，不复制整套业务页面。
2. 固定 preload/IPC、连接已有 FastAPI、展示就绪状态，再接登录和业务功能。
3. 原生选文件、证据回看、受控另存，禁止页面提交任意路径或执行命令。
4. 单独实现托管本地 FastAPI/Pi：登记自身子进程，检测已有服务，退出时只处理自身拥有的进程。Python 子进程不能直接照搬 Node utilityProcess 的启动方式。
5. 最后打包和实际安装验证。MySQL/Redis/MinIO/Qdrant 初期仍是外部依赖；安装一个桌面壳不等于离线可运行。不自动安装 Docker 或升级中间件。

桌面版本和依赖在实际子任务中核对官方文档后锁定，不照抄参考仓库的版本号。当前项目 Pi 清单为 1.4.0，参考架构文档记录过其他版本，不能把其 API 当作本项目已验证接口。进程隔离要求参见 [Electron 官方安全说明](https://www.electronjs.org/docs/latest/tutorial/security)。

## 3. MCP、Skill 与普通业务代码的选择

| 工作 | 推荐形式 | 理由与验收边界 |
| --- | --- | --- |
| FFmpeg 切音频、OCR、权限、事务、预算、状态机 | 普通业务服务/受控适配器 | 需要确定性和错误约束，不由提示词决定正确性 |
| 视频片段搜索、读取授权片段、读取已有结果 | 先做共享业务工具；有跨客户端需求再加 MCP Server | 不重复维护两套检索或权限规则 |
| Agent 接入外部笔记或受限资料库 | 有实际用例再接 MCP Client | 先选择一个受控样例服务；安装命令、凭据和数据范围均明确 |
| 学习笔记、观点审查、创作素材提取方法 | 内置模板；需打包复用时再形成 Skill | 描述方法、输出和例子；不自动增加执行权限 |
| 新视频导入、写笔记或导出 | 普通产品动作；首批不作为任意 MCP 写工具 | 有副作用，先完成幂等、归属与用户操作流程 |
| 数据库查询学习、错误注入实验 | 开发实验材料 | 不把通用 SQL、shell、网络或文件系统工具提供给正式 Agent |

**第一批 MCP 候选仅为只读视频知识接口。** `search_video_segments`、`read_video_segment`、`get_analysis_result` 为规划名称，实现时绑定服务端授权媒体和结果版本，不让模型自行提升 `userId` 或扩大检索范围。资源引用不是公开文件路径。接入外部 MCP 为 P1；向其他客户端公开本项目只读能力为 P1，先做一条协议链路，不搭插件市场。

**第一批 Skill 候选为视频学习方法。** 先实现一个 `video-study`：按主题组织、事实附证据、出题附答案、缺失信息明确。只有实际复用需要才增加 `video-review`、`video-creation`；通用摘要未必需要独立 Skill。

MCP 是连接工具与上下文的协议，见 [官方架构](https://modelcontextprotocol.io/docs/learn/architecture)。Skill 的目录与元数据参考 [Agent Skills 规范](https://agentskills.io/specification)；本项目首期只导入知识文档，不执行其中 scripts 或安装指令，也不宣称支持规范全部可执行能力。

管理页面包括：名称、版本、来源、能力列表、启用状态、允许范围、最近错误和调用记录。任务保存使用版本；编辑或禁用新配置不悄悄改变旧任务的材料。MCP 参数/schema 变化、断线和超时进入统一 Harness 异常处理。

## 4. 数据库功能多样，先体现为业务能力

MySQL 继续作为业务真源；Redis 是缓存、限流与租约；MinIO 保存视频/帧/导出；Qdrant 保存可重建向量索引。新增 SQLite 仅在桌面确有持久偏好/连接配置需求时引入，不另存一份权威分析结果，不做双向同步。系统凭据保存密钥，数据库保存引用。

| 数据域 | 建议实体（逻辑名，实现时确认迁移） | 需要支持的功能 |
| --- | --- | --- |
| 用户与媒体 | users、media_files、media_versions、collections、tags、media_tags | 分页、搜索、筛选、分组标签、归属和删除 |
| 时序知识 | video_segments、evidence_frames、index_versions | 区间查询、来源追踪、内容摘要、版本化索引与重建 |
| 任务 | analysis_runs、analysis_work_items、analysis_attempts | 原子领取、唯一约束、状态迁移、并发冲突和失败历史 |
| 结果 | analysis_results、result_evidence、result_sections | 结果版本、核心结论到证据关系、同视频多目标 |
| 对话与人工内容 | conversations、messages、notes、review_revisions | 可靠历史、分页、人工备注与复核追加版本，不改机器原结果 |
| 运行诊断 | run_events、checkpoints、model_requests、tool_calls | 有序回放、检查点核验、用量不确定标记与定位错误 |
| 能力配置 | model_configs、mcp_servers、skill_versions、run_capability_bindings | revision 冲突、启停、版本绑定、凭据引用 |
| 生命周期 | export_records、cleanup_jobs、outbox_events、schema_migrations | 固定报告、清理补偿、可靠投递、追加迁移与恢复演练 |

不是要求立即创建所有表。DB 子任务先定义关系、主外键与所有权，再按功能增量迁移；已有表和数据继续保留。不要为了“数据库丰富”同时堆叠无业务必要的 PostgreSQL/MongoDB/图数据库。

必须学习和验收：参数化查询、事务回滚、索引与执行计划、唯一键幂等、游标分页、乐观锁、状态条件更新、追加版本、Outbox、归档删除、备份恢复。每种能力对应一项业务任务和隔离实验。

## 5. Harness 异常处理契约

执行状态与质量分开。执行可为 `queued/running/stop_requested/stopped/completed/failed/timed_out/cancelled`；质量独立为 `passed/warnings/insufficient_evidence`。现有枚举通过适配逐步迁移，不在规划阶段直接替换。

错误记录至少包含：稳定 code、类别、阶段、runId、attemptId、关联请求/工具、可读说明、是否可重试、是否允许恢复、下一步操作、发生时间和脱敏诊断。返回用户的说明不含密钥、绝对私密路径或原始视频全文。

| 类别及候选错误码 | 行为 | 用户反馈与恢复要求 |
| --- | --- | --- |
| INPUT_INVALID / MEDIA_UNSUPPORTED | 不自动重试，不进入昂贵处理 | 修正输入或换视频 |
| AUTH_REQUIRED / SCOPE_DENIED | 立即拒绝；不把重新登录当作工具重试 | 登录或选择有权限的数据 |
| DEPENDENCY_UNAVAILABLE | 有期限地等待或拒绝；向量服务可降级 | 标出不可用依赖与降级方式 |
| ASR_PARTIAL / OCR_PARTIAL | 保留有效分支，记录缺失区间；两路无内容则失败 | 说明证据盲区，允许按失败片段重试 |
| MODEL_TIMEOUT / PROVIDER_5XX | 同一预算中有限重试；保存请求可能已发送和用量未知 | 可稍后重试，不显示“零费用” |
| PROVIDER_RATE_LIMIT | 识别 Retry-After，仅在剩余预算允许时有限等待 | 不跨层重试叠加，不无限排队 |
| MODEL_AUTH / MODEL_CONFIG / QUOTA_EXHAUSTED | 不盲目重试 | 提示修正配置或额度 |
| OUTPUT_INVALID | 固定 schema 校验，至多一次有字段反馈的纠错 | 仍失败保留失败尝试，不伪造结构；不做无限 JSON 修复 |
| EVIDENCE_INVALID | 可在预算内补检索/纠错，不能用放宽校验换成功 | 明确不足与疑点；人工能回看证据 |
| MCP_DISCONNECTED / TOOL_SCHEMA_CHANGED | 终止当前工具，重新发现只作用于新绑定或显式恢复 | 不静默换工具；可选工具缺失可给范围明确的部分结果 |
| TOOL_SCOPE_DENIED / SKILL_INVALID | 拒绝，不从提示词豁免 | 禁用有问题配置，保留调用记录 |
| BUDGET_EXHAUSTED / NO_PROGRESS | 停止新请求/工具，记录剩余和消耗 | 有部分产物时展示且标注未完成 |
| DB_BUSY / RESULT_PERSISTENCE_FAILED | 仅重试幂等数据库操作；写不下时停止继续领取 | 明确“保存状态未确认”，不能因为写库失败重复调用模型 |
| EVENT_CURSOR_EXPIRED / EVENT_SCOPE_MISMATCH | 拒绝错误游标或返回受控快照 | 事件断线不是任务成功，也不自动启动分析 |
| CHECKPOINT_MISMATCH / CHECKPOINT_CORRUPT | 拒绝续跑，不篡改旧材料 | 显式创建新任务；说明为何不能恢复 |
| STOP_REQUESTED / PROCESS_EXITED | 保存屏障，禁止旧执行继续提交 | 服务重启先整理状态；恢复由独立动作发起 |
| CLEANUP_FAILED / STORAGE_FULL | 保存清理意图或停止新任务 | 可查补偿队列；不把数据库删行视为所有数据已删除 |

建议初期策略：单次模型请求最多 1 次瞬态重试、单 attempt 最多 1 次结构纠错、显式有限 Agent 轮次；SDK 与 Worker 的重试要有统一归属和总预算。具体时间间隔在子任务中测量，不照抄供应商规则。外部调用无法撤回时，停止表示“不再开始新工作、迟到回复不可提交”，不保证供应商立即停止计费。

### 三种“恢复”必须分开

1. **SSE 补发**：读取持久事件，不执行工具或模型。
2. **阶段恢复**：使用有效解析/检索/结果检查点，跳过已完成昂贵阶段。
3. **Pi 会话恢复**：验证当前 SDK 会话与宿主检查点后继续模型循环；只有专项实验通过才提供，不把重新生成称为原生续跑。

恢复需绑定媒体及上下文摘要、索引、目标、模式、模型配置、Skill、工具 schema、attempt/epoch 和累计用量。新尝试只能条件更新自身状态；停止与完成竞争以事务屏障决定，旧尝试不得覆盖新结果。

## 6. 项目管控方式

采用“PRD → 带依赖的子任务 → 单项设计 → 实现和验证 → 技术记录 → 学习实验 → 用户实操回执”的链路。维护 [任务队列](../prd/task-board.md) 和 [当前进度](07-progress.md)。

功能状态和学习状态独立：AI 验证完成只标 `engineering_verified`；等待用户动手时标 `awaiting_user_lab`；用户实际反馈后才能标 `learned`。一次只激活一个子任务，前置学习未完成时先答疑或调整当前实验。用户可以明确要求跳过或改变顺序，不能把沉默当成实验通过。

技术文档记录系统事实、决策与验收；学习文档记录通俗原理、操作、失败实验和自测。实验原始数据放 `.local/learning/`，不含真实密钥且不随发布打包。公开方法文档可留在 docs，便于复用。

## 7. 当前差距与不做的工作

当前项目已有 Web、Python/Pi、上传、检索、核验和部分恢复代码；没有找到桌面工程、MCP 管理、Skill 版本管理和完整任务学习台账。发现代码不代表真实验收通过。此次仅完成规划及文档一致性检查；后续从 GOV-01 识别基线开始，每次只推进一个任务。
