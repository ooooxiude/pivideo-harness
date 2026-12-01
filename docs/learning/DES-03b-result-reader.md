# DES-03.b：桌面读取已有分析

## 任务卡

- 日期：2026-11-23；用户在后台/账号/列表交付后要求继续，当前只接已有分析读取。
- 前置：DES-03.a 已工程验收；使用现有 FastAPI 状态路由、认证、媒体归属和检查点读取服务。涉及 UX-01 的只读入口，不将 UX-01、AGT-03、SRC-06 整项标完成。
- 交付：从视频打开结果面板，按原目标/实际模式查询，显示五种状态、原警告、带时间戳的正文；失败可重试，切换条件/视频/账号清空旧结果。
- 工程状态：engineering_verified（仅本切片）。学习状态：awaiting_user_lab，个人账号与用户独立练习未验证。
- 实验：真实 Electron 和 FastAPI 路由，仓库、会话和检查点均为测试子进程内存样例；无真实业务数据写入、模型请求、付费调用。
- 范围：固定 GET 查询，不提交新分析，不枚举运行历史，不实现播放/上传/导出/安装包；正文目前是 Markdown 原文，以纯文本显示。
- [实施计划](../technical/DES-03b-result-reader-plan.md)；个人证据 `.local/learning/DES-03b/`。

## 场景、落地方案与取舍

本项验证“桌面从已登录账号读取某个视频、某个目标和模式的已有分析”，无需再运行模型。

要理解四件事：

1. 视频编号不是结果的完整身份。同一视频可以按学习、审查等模式完成不同目标；后端使用目标与模式生成检查点键。
2. “尚未开始”只针对当前查询条件，不证明该视频在所有目标下都没有结果。必须填写原任务目标；Web 自动模式应选择最终采用的实际模式。
3. “已完成”是执行状态，不代表所有结论已核验。原有 Critic 警告保留在提示和正文中，不显示“安全/正确”结论。
4. 旧网络响应可能晚到。主进程核对账号 revision，页面核对查询 revision；换视频、改条件或退出时先清空，迟到结果不能覆盖新面板。

选择复用既有 GET `/analysis/analysis-status`，而非另造只按视频的摘要接口，也没有直接嵌入整个 Web 工作台。固定桥接继续由主进程持有令牌；页面不能指定服务器或调用任意 IPC。正文采用 Vue 文本插值，没有 HTML 渲染，时间戳保留但暂不能点击播放。

该状态服务会沿现有逻辑从 MySQL 检查点读取，必要时回填 Redis 缓存。这里“只读”表示不创建分析、不改报告和业务媒体；不是承诺后端完全没有缓存写入。

## 模块、数据流与定位入口

```text
DesktopBackend.vue：视频列表 → 查看已有分析
 → DesktopResult.vue：原目标/模式 → 读取已有结果
 → preload.cjs：analysisStatus 的请求、响应和查询身份校验
 → backend-bridge.cjs：登记窗口/main frame/固定页面 + 参数白名单
 → backend-client.cjs：固定 GET、内存令牌、会话 revision、DTO 投影
 → main.py::analysis_status：认证 → owned_media_source → 目标/模式标准化
 → AnalysisStatusService.current → AnalysisCheckpoints → MySQL / Redis
```

固定输入 `{protocolVersion:1, mediaId, goal, mode}`：编号为正安全整数的规范字符串；目标最多 500 UTF-16 单元、非空；模式只允许 GENERAL/LEARNING/REVIEW/CREATION。多余 URL、userId、AUTO 等拒绝。主进程输出仅含 mediaId/goal/mode/state/message/result，不返回令牌、私有文件路径。

HTTP 不跟随重定向；单请求 4000ms、响应总上限 1MiB，正文最多 500000 字符、提示最多 2000 字符。preload 业务截止时间仍为 10000ms。未开始/排队/处理中/失败必须没有正文，完成必须有字符串正文；异常或相互矛盾的数据不会显示成成功。

401 清空当前内存身份并回到登录；403 提示无权访问，404 提示视频不存在或删除。旧账号的 401 不得清掉新账号。连接失败时当前结果清空，可点击同一按钮重试；不自动无限轮询、不发起新分析。

## 改动、取舍与 AI 验证

已执行，2026-11-23 Windows x64，沿用现有 Node 24、Electron 45.4.1 和 Python 虚拟环境，未升级依赖：

| 检查 | 实际结果 | 证据 |
| --- | --- | --- |
| 首次客户端/桥接测试 | 新查询方法缺失，5 失败、旧桥接 1 通过 | initial-red.log |
| 首次 UI 测试 | 找不到“查看已有分析”按钮，失败 | ui-initial-red.log |
| 客户端和桥接定向 | 6 通过；固定 GET、查询编码、所有状态、非法数据、401/403/404、旧账号竞争 | client-green.log |
| 模式选择初次联调 | 选项文本并入隐式标签，精确定位超时；补明确 aria-label 后通过 | ui-label-failure.log/json |
| 桌面初次并发回归 | 24 通过、2 失败；两个隐藏窗口停在点击稳定性等待，独立 UI 用例通过 | desktop-concurrent-failure.log、ui-concurrent-failure.json |
| 桌面最终回归 | 测试文件改串行执行，26 通过、0 失败/跳过 | desktop-tests.log |
| 后端相关测试 | analysis_status/media_list/readiness 共 46 通过，1 条既有 Starlette/httpx 弃用警告 | python-tests.log |
| 桌面与 Web 构建 | 均通过 | 本轮构建输出 |

并发失败没有据此修改登录业务或禁用窗口隔离；测试入口 `--test-concurrency=1` 避免多个桌面测试同时操纵窗口。不是单纯延长等待来报成功。失败日志继续保留，后续测试不能将独立成功冒充并发稳定性。

`result-ui.test.mjs` 实际启动原 FastAPI 路由，注入进程内假账号/媒体/检查点，覆盖未开始、排队、处理中、失败、带警告完成；错误模式不返回旧正文；换目标/视频与关闭清空，故意延迟响应不覆盖新条件；503 恢复、401 回登录、退出清空、响应身份不符拒绝。fixture 记录的分析请求全部为 GET 状态读取，没有提交分析。

截图 `result-warning.png` 与 `ui-result.json` **仅为隔离测试资料**，不是个人账号结果。脚本文字 `<script>...` 原样显示，测试确认没有生成 script/img/a 元素或执行。个人账号的真实报告未读取，结果质量/完整历史/证据跳转未验收。

## 实验 A：用户亲手跑通

前提：本机 API 与 MySQL/Redis 可用，有原账号和已生成的任务。当前连接方式沿用 [后台连接卡](DES-03-backend-connection.md)。

1. 在项目根目录运行 `npm --prefix desktop run dev`；如已有旧预览，先关闭旧窗口。打开的本轮新版窗口可直接使用。
2. 登录原有账号，点击某个视频的“查看已有分析”。
3. 填写该任务原来的目标，选实际模式，点击“读取已有结果”。
4. 记录编号、目标、模式、状态、提示与正文时间戳；存在 Critic 提示时一并保留。
5. 换另一个目标或模式，观察旧正文立即消失，重新查询再显示当前条件的状态。

以上是待用户执行的步骤，不是已收到的实操回执。没有记住原目标时不要通过新分析猜测结果；先从原 Web 任务记录核对。

## 实验 B：隔离异常与恢复

无需停真实数据库/Redis/API，不输入个人凭据。在项目根目录执行：

```powershell
node --test desktop/tests/result-ui.test.mjs
```

预计 1 个用例通过（AI 已实际通过；你的输出仍需自己观察）。该用例会自建随机端口的 FastAPI 与独立 Electron profile，在自己的内存 fixture 中暂时返回 503、延迟响应和撤销假会话，随后恢复并验证。fixture 名称不使用真实账号；测试关闭自己的 Electron 和 API 子进程。

定位时看 `.local/learning/DES-03b/ui-debug.json`（若失败）、对应测试日志、ui-result.json 的请求方法。旧失败记录可能仍存在，先看时间与本次测试输出，不能因文件存在就判断当前失败。不要手动向真实 8000 端口发送 `/__lab/*`；这些路径仅在测试 fixture 注册。

## 实验 C：独立排查

现象：列表显示视频 COMPLETED，结果面板却显示“尚未开始”。约束：不得提交新分析、停共享服务、改业务库或读取他人数据。

独立核对当前视频、目标、最终模式和原 Web 任务条件，选择最小查询；比较两次查询身份与状态，并说明列表媒体状态为什么不足以判断当前目标的结果。若遇到401/403/404，区分重新登录、归属限制和媒体删除的恢复方式。未运行只能记为推演。

## 自测与回执

- 为什么换模式后不能继续显示上一模式正文？
- 已完成但有 Critic 警告，应保留哪些信息？
- 退出后旧请求返回401，为什么不能清掉后续新登录？
- 无任务与后台不可用，界面怎样区分？

按 [学习回执模板](README.md#用户完成回执) 记录正常结果、异常、恢复和独立排查。未收到回执，保持 awaiting_user_lab。

## 排错、清理和原始资料

- 无“查看已有分析”：先确认运行本轮构建，重启旧 Electron；刷新页面无法更新旧 preload/主进程。
- 尚未开始：先核对原目标/模式，别把它当作整个视频没有分析。
- 读取超时或不可用：先检查后台与依赖；恢复后主动重试，不自动提交。
- profile、日志和样例保存在 `.local/learning/DES-03b/`，关闭测试后可仅清理本项目录；不清理业务数据。
- 原始依据：[目标与模式规则](../../server-python/app/analysis_submit.py)、[状态服务](../../server-python/app/analysis_status.py)、[检查点读取](../../server-python/app/analysis_checkpoints.py)、[原 Web 目标](../../client/src/useAnalysisWorkspace.js)、[结果面板](../../client/src/DesktopResult.vue)、[状态回归](../../server-python/tests/test_analysis_status.py)。引用的是本轮实际代码，不以参考文档授权外部调用。

下一候选：按前置拆分单个视频导入或已有报告消费功能；本轮不自动启动。
