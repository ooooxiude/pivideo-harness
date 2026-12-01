> 历史带读资料，2026-11-20 起不再作为当前必做流程。用户已改为工程落地与生产问题主线。当前入口：[GOV-01](../GOV-01-architecture-baseline.md)。保留首次判断、纠正和验证限制，不代表原实验已执行。

# GOV-01：现有架构基线与只读实验

状态：**主链路带读与五项职责独立概念复述已完成，完整基线验证及只读实验回执尚未齐全。** 学习仍 practicing，不标记 learned。

## 要得到什么

用自己的话解释：“我在界面提交一个视频分析目标，谁接受、谁处理、谁调用模型、谁校验证据、谁保存结果？”暂不开发桌面功能，不启动中间件、不调用模型、不读取 `.env`，没有付费操作。

前置：能够打开当前项目和 PowerShell。命令中的项目目录按本机实际位置调整。

技术路线阅读入口更新（2026-11-17）：先配合 [01 项目架构与运行](../../technical/01.项目架构与运行.md) 理解角色，再读 [02 视频输入与预处理](../../technical/02.视频输入与预处理.md) 理解材料准备；两篇均按用户指定七章组织。先读与当前问题相关的小段，不要求一次读完16篇，不以阅读替代实际验收。

## 零基础先读这里：今天到底看什么

2026-11-16 答疑补充：用户表示“看不懂代码，认为都是 Pi Agent 干的”。本次先学会区分职责；不要求直接通读代码，也不要求现在填写完整调用链表。下面依据当前源文件静态核对，未启动服务、未提交视频、未调用模型；不等于运行验收或用户已掌握。

用一个目标贯穿：**“请总结这个视频中讲到的三个风险，并给出对应时间。”**

| 你关心的事 | 谁负责 | 代码定位（暂时只认识名字） |
| --- | --- | --- |
| 把视频编号和目标发出去 | Web 客户端 | `client/src/useAnalysisWorkspace.js` 中 POST `/analysis/ai` |
| 接受请求，核对登录身份、参数和视频归属 | Python API 与提交服务 | `main.py::analysis_ai` → `analysis_submit.py::AnalysisSubmissionService.submit` |
| 把新工作交给后台 | 提交服务与 RocketMQ 队列 | `AnalysisSubmissionService._dispatch` 的 `publish` |
| 取出工作，准备视频文字、安排分析和保存 | Worker | `analysis_worker.py::AnalysisProcessor.process`；视频材料交给 `VideoContextBuilder.build` |
| 给 Pi 本次视频的访问许可，检查预算及返回结果 | 业务 Harness | `video_agent_harness.py::VideoAgentHarness.run` |
| 规划要查什么、检索证据、生成结论、自评并按反馈重试 | Pi 分析流程 | `pi-agent/src/analysis.ts::runAnalysis`，Planner / Executor / Critic |
| 在上述分析阶段实际发起语言模型请求 | Pi 会话 | `pi-agent/src/server.ts` 中 `current.prompt`；Python 通过 `pi_agent.py::PiAgentClient.analyze` 请求 Pi 服务 |
| 核对引文、时间和结论绑定是否满足规则 | Python 业务证据检查 | Pi 回调 `main.py::pi_internal_validate` → `agent_loop.py::enforce_critique` → `agent_evaluation.py::_supported`；Harness 收到最终结果后也再检查 |
| 保存结构化分析与报告 | Python Checkpoint、Worker 和数据库仓库 | `AnalysisCheckpoints.save_goal_field` → `repository.upsert_checkpoint`；`AnalysisProcessor._persist` → `database.py::update_analysis` |

这里的角色是职责划分，不代表五个角色一定是五个独立程序。当前 Worker 由 Python 服务启动后台消费线程。Harness 也是 Python 中的一组业务代码，不是另一个会思考的模型。当前源码默认选择 `AGENT_RUNTIME=pi`，也保留 `python` 分支；本次未读取 `.env`，不能据此断言本机正在使用哪条分支。

先记这一条：**界面提交 → API 受理 → 队列排队 → Worker 准备材料 → Harness 委托 Pi 分析 → Python 检查结果 → Python 保存 → 界面展示。** Pi 运行中还会回到 Python 请求检索和证据检查，并非单向流水线。已有结果可直接复用，不是每次提交都重新调用 Pi。

### 为什么不能把“证据校验”全部算给 Pi

Pi 的 Critic 会评审回答，但业务代码还会独立核对：引用时间是否落在已有片段内、引文是否出现在该片段的 ASR（语音转文字）或 OCR（画面文字）中、每条结论是否绑定了通过检查的证据。

例如原文只有“今天下雨”，却引用“今天下雪”，文字匹配应不通过。不过，引用“今天下雨”来证明“公司明年一定盈利”，文字可能匹配，推理仍不成立。现有规则不能保证语义正确；也不能把 ASR/OCR 当成绝对准确的原视频事实。

检查不通过也不总是直接丢弃结果：Pi 流程可能重试，最终仍未通过时，当前 Harness/Worker 存在保留结果并向界面发出警告的路径。不能把“检查过”理解为“保证正确”，也不能把“完成”理解为“证据全部通过”。此处仅核对源码分支，未运行验证。

### 第一个练习：先判断，不读整份文件

先只回答：“我点击提交后，界面立刻显示‘已排队’，这能证明 Pi 已经开始分析了吗？为什么？”

回答后，再打开 `analysis_submit.py`，只找 `publish` 和 `return 202` 两处。只需认识“交给队列”和“受理返回”两个动作，不用逐行翻译 Python。下方实验 A—C 留待分步带做，不作为这次答疑的先决条件。

本次 AI 已执行：只读搜索并查看上述文件和函数，确认职责及默认分支；未运行正常/异常业务实验。初始搜索猜测存在 `pi_tools.py`、`pi_runs.py`，实际文件不存在，随后定位到 `main.py` 中的内部回调接口；这属于查找路径修正，不是业务故障。原始依据为表内本项目源文件；本节没有依赖外部 API 文档。用户实验与独立练习尚无回执。

## 带读进展：从 API 到 submit

用户已贴出 `main.py::analysis_ai`，并正确判断编号 `"abc"` 不会走到 `.submit`。原因是 `int("abc")` 抛出 ValueError，异常分支 return 结束函数；字符串 `"42"` 则可以转换。这里只收到代码与概念作答，不推定用户已执行终端命令或完整业务实验。

本次继续带读 `analysis_submit.py::AnalysisSubmissionService.submit`：先规范目标和模式，再 `repository.get_by_id(media_id)` 取媒体记录，通过 `owned_media_source(row, user_id)` 检查存在性与归属，然后用目标/模式生成 digest。已有 `(media_id, digest)` 结果时返回 200，没有才 `_dispatch`。200 本身不携带这里的完整报告，页面再从读取接口获取结果；`_dispatch` 是下一小段，不代表此时已经调用 Pi。

`media.py::owned_media_source` 对不存在记录抛出 404，对其他用户媒体抛出 403；归属检查在旧结果查询之前，所以“已有结果”不能绕过权限。digest 是便于区分目标/模式的摘要，不是视频内容、权限证明或 Pi 分析产物。本次仅静态核对这些函数，未运行服务或模型。2026-11-18 用户已正确回答：不能复用别人的视频结果，owned_media_source 会拒绝访问；这属于概念作答，不等于实际越权请求已测试。

### 带读进展：从 submit 到 _dispatch（2026-11-18）

本次只看普通新任务：先在 Redis 设置媒体/目标/模式对应的 active_key，`nx=True` 表示仅在键不存在时设置，失败抛出 409；`ex=6 * 60 * 60` 为标记六小时有效期，不是分析时长承诺。再检查用户级和全局频率许可，未获许可删除本次标记并返回 429。通过后 `publisher_factory().publish` 向 RocketMQ 发布 mediaId/action/contentHash/userGoal/mode，普通任务 action=START_ANALYSIS；视频文件本体不在消息中。

发布成功后尝试通过 Redis 发 QUEUED 通知，最后返回 202。RocketMQ 的业务任务投递与 Redis 的页面状态通知是两件事；当前排队通知失败会记警告，不撤回已投递的任务。发布步骤异常会尝试清理本次标记并抛出“任务提交失败”，不是直接调用 Pi。修订任务有独立 plan/revision 分支，当前不展开。

AI 已只读核对 `_dispatch`、RocketMQPublisher.publish 和频率许可入口，未运行 Redis/MQ/服务或模型。下一道预测：第一次提交已成功入队、尚无结果、active_key 仍在时，再提交相同媒体/目标/模式，会在哪里拒绝？待用户作答后继续看 Worker 领取。

### 带读进展：队列消息交给 Worker

用户已正确指出相同任务在 Redis 标记仍存在时抛出 409；第二次请求不会再次发布 RocketMQ 消息，不影响第一次已入队任务。尚无实际重复提交实验回执。

本次静态核对 `main.py::lifespan`、`analysis_worker.py::AnalysisWorker._run` 与 `rocketmq_consumer.py::RocketMQConsumer.run/poll_once`：启用 Worker 时，服务生命周期调用 worker.start；后台建立 consumer 和 processor，定义 handle(message)，再通过 consumer.run(handle, stop_control) 把处理函数交给消费者。收到消息后 consumer 内部执行 handler(item.message)，这里的 handler 就是传入的 handle；handle 先检查租约，调用 processor.process(message)，再检查租约。lease.check 是确认当前执行仍有权继续，不是调用模型。

`AnalysisProcessor.process` 先校验消息字段、建立执行协调并核对媒体存在性；之后才进入上下文和分析分支。收到消息与 Pi 开始分析不是同一时刻。本节只学“函数作为参数传递、收到消息时再调用”这一段，不展开 MQ 协议/偏移提交/故障重试，也未运行中间件或模型。下一道预测：消息已成功发布，但 Worker 尚未开始消费时，界面能否显示已排队？等待用户回答后再看 process 中的材料准备。

### 带读进展：Worker 的入口检查

“Worker 尚未消费能否显示已排队”一题，用户初答不能；已解释排队通知由提交服务在 MQ 发布后尝试发出，不依赖 Worker 消费。用户表示理解并继续，尚未独立复述此区别，不记为该点已掌握。

本次继续 `analysis_worker.py::AnalysisProcessor.process` 的开头：消息应为字典，mediaId 是正整数，action 属于 START_ANALYSIS/REVISE_ANALYSIS，userGoal 是非空字符串。格式不合法进入失败消息处理并 return，不调用 Pi。通过格式检查并取得执行租约后，Worker 再从数据库读取媒体；若媒体已不存在，清理相关残留状态、标记本次处理结束并 return。

重点是提交受理与后台执行之间有时间间隔，API 曾检查视频存在不代表 Worker 执行时仍存在。此处 return 是结束当前消息处理，不是把新 HTTP 响应送回先前提交页面。本次只静态读代码，未制造删除/消息异常或运行模型。下一小判断：视频在排队期间被删除，Worker 查不到记录时会不会继续调用 Pi？通过后再带读上下文准备。

### 带读进展：准备视频上下文

用户已正确指出媒体不存在时 cleanup/terminal/return 分支不再调用 Pi，其中 return 结束本次 process。仍为源码判断，没有真实删除实验。

本节限定“媒体存在、没有可复用分析结果”的正常分支：Worker 记录 VIDEO_CONTEXT，然后调用 `_context(media_id, media["file_path"], content_hash, trace)`。`_context` 先用 checkpoints.load_context 读取已保存材料；有材料就返回。未命中时，在协调锁内再次检查并尝试复用相同内容材料，仍没有才 `self.builder.build(source, "", trace)`，成功保存上下文。当前 builder 为 VideoContextBuilder，将 ASR（语音转文字）和 OCR（画面识字）结果按时间合并为 segments；上下文不是分析报告，也不代表 Pi 已执行。

初次带读先认识 load_context/return cached、builder.build 与 context.segments，不展开线程、租约和去重算法。片段示意为 startMs=0、endMs=60000、transcript 和 ocrTexts，仅假文字帮助理解，不是实际视频运行结果。下一小判断：同一视频已有可用上下文、换了分析目标，是否必须重新做 ASR/OCR？先由用户回答，再读将目标附入上下文与 Harness/Pi 分支。

本次 AI 只读核对 process、_context、VideoContextBuilder.build/_merge 和构造绑定；未运行转写/OCR/模型或改业务代码，学习仍 practicing。

### 答疑：材料怎样保存

用户已识别 ASR/OCR 是文字及时间材料，追问是否按文本保存。当前实现：原视频通常为 MinIO 对象，MySQL 媒体行保管引用；OCR 抽出的图片通常上传 MinIO，片段 evidenceFrames 保存引用。上下文只包含 source 引用和 segments 等结构，不内嵌视频/图片二进制；图片上传失败代码还有原视频时间定位的回退引用。

`AnalysisCheckpoints.save_context` 先把 userGoal 置空，再用 json.dumps 将 Python 字典编码为 JSON 字符串，repository.upsert_checkpoint 写入 MySQL 的 agent_checkpoints，checkpoint_key=media:context，payload 的实际声明类型是 LONGTEXT。随后同一 JSON 由 Redis Hash 缓存，正常读取先缓存，没缓存再查数据库。JSON 是文字的组织格式，LONGTEXT 是数据库列类型，不等于本机生成一个 .txt 文件。

只读核对了 save_context/_read、database.py::upsert_checkpoint、video_context.py 帧上传与 migrations/001_core.sql，未访问实际数据库、视频或模型。初次按猜测的 schema.sql 路径搜索失败，随后用文件列表定位到 001_core.sql；这不是数据库运行故障。关于更换目标是否重做 ASR/OCR 的独立判断仍未收到作答。

### 带读进展：材料加目标，交给 Harness

用户已正确回答相同视频有可用 context 时可以 load_context/return cached，不必因目标变化重做 ASR/OCR；这验证了材料复用的概念理解，不等于已执行复用实验。

当前继续 `state = self.pipeline({**context, "userGoal": goal}, media_id, mode, trace)`：`{**context, ...}` 创建外层新字典，保留材料字段，后写的 userGoal 使用这次目标；不把这次目标写回共用上下文。这里只是外层浅复制，不宣称深层材料对象不可变。state 接收分析流程返回的执行产物，不是准备阶段的 context。

构造函数默认将 self.pipeline 设为 self._pipeline。源码默认 AGENT_RUNTIME=pi，当前仅沿 Pi 分支带读，未读取真实配置；该分支在 AgentBudget 内创建 VideoAgentHarness 并调用 run(context, media_id, user_id, mode, trace)。Harness 先读 goal=context["userGoal"]，检查目标和 segments 非空，后续才到许可与 Pi 调用。本次停在材料/目标交接，不展开下一段分析请求。

本次静态核对 process/_pipeline/构造函数和 VideoAgentHarness.run 入口；未运行服务/模型，未修改业务代码。save_stage 记录阶段，材料写入发生在 save_context，二者不能混淆。下个小判断：保存材料里的 userGoal 为空，本次 goal 为“整理自测题”，传入 Harness 后读取的 userGoal 是什么？

### 带读进展：Harness 检查预算、签发许可并请求 Pi

用户已正确回答合并后 Harness 读取“整理自测题”，确认本次目标覆盖新字典的旧空值；只是代码判断，未执行真实分析。

本次只读 `VideoAgentHarness.run` 的 check_budget → capability_factory().issue(user_id, media_id) → pi_client_factory().analyze(...) → check_budget。预算检查使用当前 AgentBudget 的时间、已记录 Token 估算及启用时的费用上限；不是简单检查账户余额，不宣称有跨恢复持久预算账本。

当前 PiCapabilityService.issue 将用户ID、媒体ID和失效时间签入凭证；内部搜索验证签名/范围/时间，并再次核对媒体归属。凭证未绑定目标/任务版本，不能说已有完整 run/attempt 许可体系，也不能理解为数据库账号或任意媒体权限。这里不展示真实凭据、不读取配置。

PiAgentClient.analyze 组装 goal/mediaId/userId/capability/mode/maxRounds（可带 revisedPlan），通过 _invoke 向本地 Pi 服务 POST /agent/analyze；Python 这层提交分析请求，后续供应商模型请求由 Pi 服务处理。本次未执行 analyze，未运行模型或预算/越权实验。下个预测：用户7、视频42的有效许可，被拿去请求视频43时，范围校验应否通过？用户回答后再进入 Pi 的分析阶段。

### 带读进展：Pi 的三个阶段与有限返回

用户正确回答视频42许可不能访问视频43；已补充 issue 是签发，真正使用时由 verify 核对范围，不将源码回答当越权实验。

Pi 服务在 `server.ts` 接收 /agent/analyze 并调用 runStructuredVideoAnalysis，后者调用 `analysis.ts::runAnalysis`。这边代码为 TypeScript。正常无 revisedPlan 时 Planner 根据目标和工具材料产生 understoodGoal/tasks（1—5项）；Executor 按计划与前轮反馈检索、生成结构化结论/证据/模式段落；Critic 评审目标覆盖和证据，并可再次检索。阶段共用模型配置，切换阶段时当前实现创建新 Pi 会话；不能说只有一次模型请求或天然有三个不同模型。

每轮模型 Critic 之后，review 回调还请求 Python /internal/pi/runs/validate，结果再按 CritiqueSchema 解析；反馈列表非空时不能保留 passed=true。源码退出条件 `critique.passed || round === request.maxRounds` 表示通过或达到上限就返回 plan/result/critique/round；未通过且尚有轮次才继续执行/评审。最后一轮未通过不意味着成功核验，当前上层另有保留警告的路径；静态理解不等于答案质量已验收。

本轮只读核对路由、runAnalysis、阶段会话和 review 回调，未运行真实/替身模型，GOV-01 仍 practicing。下一小判断聚焦最大轮次时的未通过返回，之后继续 Python 对结果的最终检查与保存。

### 带读进展：Python 复核结果与保留警告（2026-11-20）

用户已正确回答最多两轮时第二轮未通过仍返回，不继续第三轮；经过 || 条件解释，明确达到上限不把 passed 自动改为 true。没有执行模型轮次实验。

本次沿 `VideoAgentHarness.run` 的返回后路径：valid_plan/valid_result/轮次检查不合格抛出异常；结构合法后 `enforce_critique(context, result, normalize_critique(response.get("critique")), mode)` 独立核对结构缺口、反馈、引文来源/时间/文本以及每条结论的证据绑定。`agent_evaluation.py::_supported` 对保存的 ASR/OCR 文本规范化后做片段内包含匹配，不是原视频真伪验证，也不是语义因果证明。

证据无法核验时设置 critique.passed=False、补充 unsupportedClaims/requiredTimestamps/feedback。当前实现仍有保存这些结构合法但核验未通过产物的路径，不能解释为一定丢弃错误引文或证明结论可靠。Harness 保存阶段按 passed 选择 completed 或 warnings，Worker 后续会再写阶段并根据 critique.passed 为页面结果附警告；质量应看 critique，不能只看 COMPLETED。

AI 只读核对 Harness、enforce_critique、_supported 及 Worker 的保存/警告分支，未启动服务、数据库或模型，未改业务代码。后续再细读保存入口；本轮自测为“引文在识别文字中存在，能否必然证明结论正确”，用户独立回答前不记为掌握。

### 带读进展：保存结构化结果和展示文本

用户已正确判断“今天下雨”不足以证明课程适合所有初学者。针对其引用 invalid/unsupported 代码，已补充当前规则只核对文字/时间及结论证据绑定，不能保证自动发现语义不支持；不把原文匹配当语义质量通过。

当前保存路径：Harness 把 goal/plan/result/critique/round 组成 state，save_goal_field 将其编码成 JSON，写入 agent_checkpoints.payload（目标键 goal:<digest>:result），再更新 Redis 缓存；plan/criticState 另有检查点。Worker 接到 state 后还会保存结果检查点，并由 _persist 用 result_to_markdown 渲染 state["result"]，update_analysis 写入 media_files.ai_summary，可同时补充空的 transcript_text。展示文本渲染不再次调用模型。

当前结构化检查点保留 critique.passed；ai_summary 的 Markdown 本身在 _persist 中未附 Critic 警告，后续完成事件/状态查询根据 critique 动态加警告。不要因存储或页面显示 COMPLETED 就认定证据通过。也不要将 media_files.ai_summary 单字段当成完整结果版本历史；当前按媒体/目标/模式保存的检查点与后续设计的不可变结果版本不同。

本次只读核对 Harness/AnalysisCheckpoints/Worker/MysqlMediaRepository 的实际写入和通知调用，未访问真实库或清理缓存。下一小判断：某条 Redis 缓存过期，但 MySQL 结果还在，是否必须重调 Pi 才能看到旧结果？只作预测，不执行故障注入；之后带读页面读取入口。

### 带读进展：查询状态、实时通知与页面展示

用户正确回答缓存过期不需要模型，并引用 Markdown 渲染；已补充根本原因是 load_result 可在 Redis 未命中后读取 MySQL，不必让 Worker 重新运行。没有实际使缓存过期或请求旧结果。

当前真实读取入口为 GET /analysis/analysis-status，校验身份/媒体归属后调用 AnalysisStatusService.current：按媒体/目标/模式找结果，生成 Markdown 并附必要警告，返回当前状态。页面 `useAnalysisWorkspace.js` 在读取到 COMPLETED 时将 status.result 写入 sidebar.value.content。读取旧结果不调用提交服务、Worker 或 Pi。

实时入口为 GET /analysis/analysis-events：建立 Redis 订阅，读取当前状态快照，再通过 task_events.py 的 TaskEventResponse/stream_events 发送 event: task-status 与 JSON data。Worker→Redis通知→FastAPI SSE→Vue，浏览器并不直接连接 Redis。页面按 QUEUED/PROCESSING/COMPLETED/FAILED 更新状态；完成使用返回的 result 展示。当前连接没有持久事件游标，重连取得当前状态与实时通知，不承诺逐条重放全部历史事件。

本轮仅静态核对两路由、AnalysisStatusService、task_events.py 和前端读取/订阅回调；未启动页面或服务，未验证断线恢复。当前读码链路已走到展示端，仍需用户独立复述、正常/异常/独立只读练习，不标 learned 或自动开始 L02。下一小判断：页面关闭后重新打开，结果已保存时，应重新提交分析还是先查询状态？

## 用户独立复述回执（2026-11-20）

用户已用自己的话说明：Python API 接受目标；Worker 从队列接收任务并准备材料；Pi 调用模型规划/生成/自评；Harness 另做证据检查，文字匹配不能证明推理支持；MySQL 保存结果，页面主动查询或订阅通知。五项职责的概念复述通过。补充精确分工：Python 仓库代码执行写入，MySQL 持久保存，页面通过 FastAPI 查询或 SSE 取得数据，并不直接读 MySQL/Redis。

该回执是文字复述，不是终端、模型或数据库实验结果；尚不据此完成全部 GOV-01 或更新 learned。下一步仅做本项只读定位：PowerShell 在项目目录运行 `Select-String -LiteralPath 'server-python/app/database.py' -Pattern 'def upsert_checkpoint' -Context 0,9`，观察函数名和 INSERT INTO 后的表名，提交真实输出。此命令只读取源码，不连接业务数据库、不执行 SQL 或模型调用。

## 先认识五个角色

- **客户端**：收集目标、展示过程和答案。现有是 Vue/Web，未来增加 Electron 入口。
- **API**：检查身份、输入和媒体归属，接受任务，不在一个请求里等待所有长视频工作。
- **Worker**：从任务队列取得工作，做解析、上下文和分析编排。
- **Pi Agent**：在允许的工具和轮次内计划、执行、核验；它不应直接掌握数据库或对象存储管理凭据。
- **Harness**：业务侧控制边界，验证 Pi 返回结构与证据，约束预算、权限和任务状态。

当前已分步静态核对的阅读链路（未运行验证）：

```text
client/src/useAnalysisWorkspace.js
  → server-python/app/main.py（/analysis/ai）
  → analysis_submit.py（任务受理）
  → RocketMQ / rocketmq_consumer.py
  → analysis_worker.py
  → video_agent_harness.py
  → pi_agent.py → pi-agent/src/server.ts / analysis.ts
  → 工具回调及证据核验
  → analysis_checkpoints.py / database.py
  → task_events.py → 客户端
```

这是阅读导航，不是每个请求严格同步经过上述全部文件的声明。实际入口、重用分支和失败分支要在执行本任务时核对。

## 三个实验分别学什么

- A：把流程里的一个角色，对应到真实文件中的一小段代码。初次只找 API 入口，不要求追完整条链路。
- B：认识“读取文件失败”的报错，并通过改正路径恢复读取。这是终端操作练习，不是验证分析系统能否恢复故障。
- C：区分“引文在原文里”和“引文足以证明结论”。先用中文判断，再由 AI 带看检查代码。

这三项不是让你现在上传视频或运行分析。PowerShell 是输入命令的终端；下面的命令只查找或读取代码，不会执行那些业务代码。

## 实验 A：先只找一个 API 入口（带读）

目标：在项目里找到“界面从哪里提交分析任务”。先不填写完整调用链表。

打开 PowerShell，依次运行：

```powershell
Set-Location -LiteralPath 'C:\path\to\pivideo-harness'
Select-String -LiteralPath 'server-python/app/main.py' -Pattern '/analysis/ai','def analysis_ai'
```

第一行 `Set-Location`：把终端的当前目录切换到项目文件夹。第二行 `Select-String`：在指定文件里搜索两段文字。`-LiteralPath` 后面是文件路径；`-Pattern` 后面是要搜索的文字。

预期能找到以下两行，前面还会显示文件路径和实际行号：

```python
@app.post("/analysis/ai")
def analysis_ai(
```

第一行：登记一个地址，界面可以用 POST 请求向它提交任务。第二行：定义负责处理该请求的函数，名字叫 `analysis_ai`。这里仅展示真实函数的开头，不是可以单独运行的完整代码。暂时不用理解 `@` 的语法和函数后面的全部参数。

本次只记录两项：入口地址 `/analysis/ai`、处理函数 `analysis_ai`。把搜索输出贴给 AI，可以逐行带读；没有输出或报错也照实记录，不自行猜测。

后续在同一 GOV-01 中，再分步找到 Worker、Harness、Pi、保存位置，最后一起补全“角色 / 文件和函数 / 输入 / 输出 / 保存位置”五行表。不要求现在独立填写。完整链路和失败影响仍是 GOV-01 的验收目标，这个入门步骤只完成其中一小部分。

## 实验 B：观察读取失败，不破坏服务

这是终端基础练习，等 A 的输出看懂后再做。`Test-Path` 是问“这个文件存在吗”；`Get-Content` 是“把文件里的文字显示出来”；`-TotalCount 15` 表示只显示前 15 行。这里显示代码文字并不等于启动程序。

先确认正常文件存在，再读取一个故意不存在的文件名：

```powershell
Test-Path -LiteralPath 'server-python/app/video_agent_harness.py'
Test-Path -LiteralPath 'server-python/app/__gov01_intentionally_missing__.py'
Get-Content -LiteralPath 'server-python/app/__gov01_intentionally_missing__.py' -ErrorAction Continue
Get-Content -LiteralPath 'server-python/app/video_agent_harness.py' -TotalCount 15
```

预期：第一项为 True，第二项为 False；第三项报告找不到文件；最后一项恢复正常读取。若你的工作区恰好有该实验文件，换一个明确不存在的文件名，不要删除现有文件。

解释：这是终端读取路径错误，**不是** ASR 失败、模型超时或业务保存失败。实验教你先确认错误来自哪一层；当前不运行服务，不能用这个实验声称验证了 Harness 错误处理。

恢复：改正路径即可。全程只读，没有需要删除的实验数据。

## 实验 C：先用中文判断证据（独立练习）

暂时不要求读 `enforce_critique`。使用原创假片段：00:10—00:20 的语音文字只有“今天下雨，地面湿滑”。判断下面两条证据分别哪里有问题：

1. 结论“今天下雪”，引用 00:12 的“今天下雪”。
2. 结论“公司明年一定盈利”，引用 00:12 的“今天下雨”。

记录：引文能否在给定片段找到？即使能找到，它能证明结论吗？这个练习不调用模型，也不需要改代码。

用户作答后，AI 再带读 `agent_loop.py::enforce_critique` 和 `agent_evaluation.py::_supported`，将中文判断和代码规则对应。之后再一起画正常通过、未通过但保留警告的分支；未运行部分标为“源码观察，未运行验证”。

## 当前学习观察与验证边界

2026-11-16：用户已用自己的话复述界面、API、队列、Worker、Harness、Pi 的主要流程；对“排队不代表已开始分析”的结论判断正确，但不能由排队画面断言 Pi 尚未开始。需继续澄清：队列通常放视频编号、分析目标等任务消息，不是整个视频文件；Pi 自评之外还有业务规则检查与保存。

本轮 AI 只读复核 `main.py` 的路由与函数定义，以及 `analysis_submit.py` 发布的任务字段；修改学习材料，未运行服务、模型或异常实验。初始练习要求独立搜索多文件并填写完整表，超过用户当前阅读能力，现改为单入口带读、终端报错基础和中文证据判断。用户尚未提供终端输出或实验 C 作答，不能记为实验通过。

## 自测

1. 为什么客户端和 Pi 都不应直接随意查询数据库？
2. SSE 连接断开和后台任务失败有什么不同？
3. 现有 Web 与未来 Electron 应共享哪些业务能力，哪些权限应留在主进程？

完成后按 [学习回执](../README.md) 记录观察，提交给 AI。当前不能把“读完本文”记作学会。

参考：[本项目 README](../../../README.md)、[Harness 迁移说明](../../pi-harness-migration.md)、[本轮总体方案](../../technical/00-product-blueprint.md)。
