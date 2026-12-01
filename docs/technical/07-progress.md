# 当前实现、验收与学习进度

2026-12-01 RELEASE-01.a 首次 GitHub 源码交付的隐私准备。工作区原无 Git 元数据及磁盘上的 `.gitignore`，从空历史建立 `main`，排除真实环境变量、本地模型设置、数据库目录、截图和实验产物。清理文档中的本机路径，模型配置测试使用无密钥模板。Gitleaks 8.30.1 扫描暂存区 305 个文件无命中，Pi Agent 测试 113 项通过。用户在浏览器授权另一个 GitHub 账号后，首个提交的作者和提交者使用该账号的 `noreply` 邮箱，创建的 GitHub 仓库可见性已确认为私有。发布核对以远端 `main` 与本地提交一致为准。范围覆盖首次源码快照，学习状态 awaiting_user_lab。见 [学习卡](../learning/RELEASE-01a-github-privacy.md)。下一项候选为用户核对 GitHub 上的提交并完成隔离实操。

2026-11-24 HIST-01 最新外观反馈：用户否定头像方案，已移除头像框、账号卡片与“当前账号”标签，恢复荧光绿等宽 `:: 用户名 ::` 样式；退出按钮并入用户名旁，历史记录位于整个用户组右侧，“系统就绪”保持移除。Web 构建通过；本轮仅导航模板和样式修订，未重跑业务测试、未取得新视觉实测，学习仍 awaiting_user_lab。下方头像方案仅保留为历史记录。

2026-11-24 HIST-01 用户截图修订：导航改为“本地首字符头像框＋明显账号名 → 历史记录 → 退出”，删除“系统就绪”展示及专用计算/样式；不新增头像上传能力。修订后 Web 构建通过，视觉仍待用户反馈；属于本次历史入口任务，不激活新模块。

2026-11-24 HIST-01（本次当前任务）：用户收敛为先实现 Web 主页“历史记录”，暂不设计 Skill。复用现有账号/媒体归属和 MySQL result Checkpoint，新增分页历史列表与只读详情，展示视频、原目标、模式、更新时间、正文和原核验警告；刷新/重登可再次查询，退出卸载并隔离迟到响应。映射 AC-04、WS-03 及 UX-02 的已有结果消费切片，不将完整 UX-02 的 attempt/持久事件/桌面前置标完成。前端 43 项、后端相关 59 项通过，Web 构建通过；真实 MySQL 以 owner=-1 隔离空查询成功。初始 pytest 根目录导入失败，改为 server-python 工作目录后通过；1 条已有弃用警告。浏览器控制管道不可用，个人账号、视觉和窄屏未实测。没有模型请求、迁移或业务数据改写。工程 engineering_verified（自动检查范围）、学习 awaiting_user_lab，见 [学习卡](../learning/HIST-01-analysis-history.md)。同一目标/模式只有当前保留 Checkpoint，已覆盖版本无法补回；Redis 临时追问不等于长期存档。下一候选为用户验收历史查看，再单选运行版本或追问持久化，不自动开始。

2026-11-24 FIX-01 反馈补修：用户仍看到独立的 `0–60000ms`，明确要求 `xx:xx` 分秒。复现原规则漏掉无 OCR/ASR 前缀的区间（新增用例先 1 失败），扩展统一转换并处理仅含引用的行内代码；合法区间输出 `00:00–01:00`，复用现有跳转，显示/复制/下载一致。前端 39 项、定向 10 项通过，构建通过；HTTP 确认 5175 的 Vite 正提供更新模块。未核验实际视频 DOM、未重新调用模型或改业务数据。仍属于 FIX-01，工程本次自动检查通过/实际页面待用户确认，学习 awaiting_user_lab；见 [补修记录](../learning/FIX-01-readable-evidence.md)。下一动作是当前结果显示反馈，不开始新模块。

2026-11-24 NAME-02：按用户截图调整 Web 品牌为 `Pivideo-harness`，复用 Space Grotesk，以 700/500 字重、紧凑字距和荧光绿连字符适配现有深色页面；浏览器标题和描述同步大小写。仅页面展示维护，项目运行名称与数据配置保留。`client` 的 `npm run build` 通过；页面控制连接不可用，无界面截图启动被自动审批策略拦截，未取得真实视觉验收，不宣称窄屏实测通过。工程为实现/构建通过、视觉待确认；学习 awaiting_user_lab，见 [学习卡](../learning/NAME-02-brand-typography.md)。当前单项止于此，下一候选为用户反馈后的字标微调，不启动其他模块。

2026-11-24 当前修正 FIX-01：用户指出视频分析报告出现 `OCR @0-60000ms`、`ASR @120000-180000ms` 等难懂标记。已完成已有 Web 结果消费的局部可读性修正：显示、复制、下载兼容旧区间引用，来源显示中文，时间复用现有回看链接；Python 报告来源翻译，Pi/Python 生成提示避免在正文泄露内部引用格式，原始证据枚举/引文不变。本机前端 36 项、Pi 15 项、后端相关 111 项通过，Web 构建和 Pi 类型检查通过；后端 1 条已有弃用警告。根目录 Python 缺 pytest、前端初始 2 个失败及后端旧标签断言失败已在 [学习卡](../learning/FIX-01-readable-evidence.md) 记录。本次没有真实模型调用、数据库迁移、重新分析该视频或浏览器人工验收。工程 engineering_verified（本次自动检查范围），学习 awaiting_user_lab；下一候选为用户核验原视频阅读效果，未自动开始下一模块。

当前产品范围遵循最新 AGENTS.md：维护 Web、浏览器扩展和 Python 后端，桌面方向已取消。以下桌面交付内容作为历史记录保留，不作为后续默认目标。最初读取时 docs 尚不存在；用户补充后已重读当前进度、学习模板及需求队列，并以本次局部维护卡记录，不补造旧状态。

更新：2026-11-23 21:50。完整工作台 Windows x64 安装包已生成，并已从正常完整性副本安装到 `%LOCALAPPDATA%\Programs\pivideo-harness`；真实启动、内置后端冒烟和卸载验证均通过。DES-06 仅安装包切片 engineering_verified，整项仍依赖 UX-01、QA-05 与真实视频任务。安装包未签名。个人账号与真实分析链路仍未由用户验收。

## 当前游标

2026-11-23 完整桌面端安装包：按用户要求完成打包与安装验收，复用已通过冒烟的内置后端，没有重建应用/后端。首次安装反复提示“pivideo-harness 无法关闭”，静默安装还会以退出码 0/2 结束且不写文件；排查确认项目目录由沙箱写入，构建出的 setup 带 `Mandatory Label\Low Mandatory Level` 低完整性标签，低完整性进程无法写入 `%LOCALAPPDATA%\Programs`、也无法关闭普通进程。把 setup 复制到桌面根目录（或 `%LOCALAPPDATA%`）后新文件为正常完整性，安装成功；`icacls` 可复核标签。可用安装包：`C:\path\to\downloads\pivideo-harness-0.1.0-windows-x64-setup.exe`（162,663,410 字节，SHA-256 `c479a16eb74cda8479c19a5dbece05150b022b27857813fc7da2648ca541da59`），备份在 `%LOCALAPPDATA%\pivideo-harness-setup\`。已静默安装到 `%LOCALAPPDATA%\Programs\pivideo-harness`，写卸载注册项与开始菜单快捷方式；Playwright 从已安装 exe 启动，窗口标题/URL/完整工作台内容正常、无页面错误。`installer-overrides.nsh` 停用了默认的“按安装目录路径前缀查找进程”检查，避免在特殊目录把安装器自身误判为应用。测试限制：沙箱禁止管道子进程，`node --test` 直接运行 17 个文件均 EPERM；单进程模式 53 通过/18 失败，失败均可追溯到该限制，不能宣称测试全部通过。安装包未签名、未设图标，外部 MySQL/Redis/MinIO/MQ/Qdrant/FFmpeg/Tesseract/模型服务不在包内。证据 `.local/learning/DESKTOP-FULL/final-installed/`，学习卡 [DESKTOP-FULL-installer-delivery](../learning/DESKTOP-FULL-installer-delivery.md)，清单 [desktop-complete-implementation](desktop-complete-implementation.md)。DES-06 整项未验收；下一项候选为用户亲手登录/跑一条真实任务，或按前置选择下一功能切片。

2026-11-23 运行前置排查：用户反馈安装后“什么都运行不了”。检查发现 API 8000 在线、MySQL/Redis 就绪，但 MinIO 9000、RocketMQ 9876/10911、Qdrant 6333、Pi 3100 均未运行；桌面顶部“系统就绪”只是界面空闲状态，不查询后台依赖，容易误导。已启动 `minio`、`qdrant`、`rmqnamesrv`、`rmqbroker` 容器和 `pi-agent`，后端 `doctor --json` 的九项检查全部 pass。上传仍要求先注册/登录；桌面自带的“启动应用后台”需先在“运行设置”选择 `.env`，否则会缺少数据库/模型配置。详见 [安装交付学习卡](../learning/DESKTOP-FULL-installer-delivery.md#运行前置与系统就绪的真实含义)。

2026-11-23 DES-03.b：用户继续后，只激活已有分析读取，依赖已验收 DES-03.a。新增固定 analysisStatus，复用现有 GET /analysis/analysis-status 与媒体归属/检查点服务；列表可打开结果面板、输入原目标/实际模式，显示五种状态、原 Critic 警告和纯文本正文。改查询条件/视频/退出立即清空，页面与账号 revision 拦截迟到结果；401回登录，403/404明确显示。未提交分析、未调用模型、未改真实业务数据或后端路由。

验证：先记录缺方法/缺按钮失败，再完成客户端、桥接及真实 Electron + FastAPI 路由（隔离内存仓库）联调。模式标签定位失败修正；初次并发回归24过2失败，隐藏窗口点击等待超时，测试入口串行后26项全过；相关Python46项通过（1条已有弃用警告），桌面/Web构建通过。保留失败，不称个人账号/报告质量已验收。见 [学习卡](../learning/DES-03b-result-reader.md)、[计划](DES-03b-result-reader-plan.md)，证据 `.local/learning/DES-03b/`。本切片 engineering_verified / awaiting_user_lab，原78项与UX-01/AGT-03/SRC-06整项状态不变；下一候选按前置选择单个导入或结果消费切片，未开始。

交付复核：56处相对链接及相关语法检查通过，真实 /health/ready 的 MySQL/Redis 仍就绪。正常关闭本轮先前启动的旧预览窗口，重新启动现有构建，日志已到 WINDOW_VISIBLE；新版窗口保留给用户，需重新登录。当前快照 `.local/learning/DES-03b/delivery-status.json`。

2026-11-23 交付复核：API 在线，但原 mysql/redis 容器已停止，/health/ready 实际返回 ready=false；未将此前成功记录当作当前状态。重新启动同一组已有容器（不拉取镜像、不清数据），两容器 healthy，/health/ready 恢复 ready=true。重新构建并启动桌面，实际记录 MAIN_STARTED / APP_READY / WINDOW_LOADED / WINDOW_VISIBLE，窗口保留给用户登录。证据 `.local/learning/DES-03/delivery-status.json`；本次未使用个人账号，不改变学习状态。

2026-11-23 DES-03.a：按用户“直接接入后台，加功能连接”，直接完成一个账号与只读视频列表闭环。DES-02 工程前置已满足，必要环境核对纳入本次，不单独宣称 GOV-02 全范围/课程完成。初期 8000 未运行、mysql/redis 原容器停止；使用现有虚拟环境启动 FastAPI，分析消费者禁用，仅复用原镜像启动 mysql/redis，不迁移/清空数据。真实 /health 返回 UP，新 /health/ready 返回 account-library 范围 mysql/redis 就绪；真实桌面已接该 API，尚未使用个人账号登录。

固定接口新增 backendStatus/login/logout/listMedia，主进程持有内存 token、严格回环 HTTP/响应/来源校验、会话 revision 隔离；页面显示真实后台状态、登录、刷新/空列表、失效与退出。只读依赖就绪不冒充分析系统就绪。真实 API 路由配隔离内存仓库的 Electron 联调通过，含登录/列表/导航恢复/503 恢复/401 清空/退出；桌面共 20 项通过，Python readiness/media_list/doctor 共 16 项通过（1 条已有弃用警告），桌面与 Web 构建通过。初始缺模块/测试工厂错误/导航列表未恢复均保留。见 [学习卡](../learning/DES-03-backend-connection.md)、[计划](DES-03-backend-connection-plan.md)，证据 `.local/learning/DES-03/desktop-tests-final.log`、python-tests.log、real-backend-status.json、ui-result.json 与两类截图。DES-03.a engineering_verified / awaiting_user_lab；父 DES-03、CFG-01 仅记录本切片，不冒称全项验收。当前 API 与 mysql/redis 保留运行，未启动 Pi/MQ/模型。下一候选为已有结果读取或导入的单个切片，未自动开始。

2026-11-23 DES-02：用户要求继续后，只实施固定 preload/IPC 健康检查。页面只公开 healthCheck；主进程检查登记窗口/main frame/固定 URL 和请求版本，preload 有 1500ms 截止时间及严格/脱敏回执。工作台增加“检查桌面连接”，明确不是视频服务就绪。真实本机替身覆盖正常、非法参数、另一窗口拒绝、未登记频道拒绝、超时、坏响应、内部异常与恢复；桌面 10 项全过、Web 构建通过。初次缺模块/缺按钮失败和测试端 require 不可用修正均保留。证据 `.local/learning/DES-02/desktop-tests.log`、bridge-result.json、bridge.png、timeout.png；[学习卡](../learning/DES-02-fixed-health-bridge.md)、[计划](DES-02-bridge-plan.md)。本次未启动真实服务/模型、未改数据或凭据。DES-02 engineering_verified / awaiting_user_lab；下一候选 GOV-02 环境诊断，满足前置后才做 DES-03，均未开始。

2026-11-23 DES-01 最终恢复（以下此前失败记录作为历史保留）：旧版诊断指定名称需要管理员权限，其错误 5 不能证明普通用户受限，已撤回该结论并修正无名探测。实际定位到依赖中的 electron.exe 低完整性标签：普通 Node 进程完整性 8192，该映像启动后为 4096。用户在普通终端运行 runtime:install，将已校验的官方组件按默认权限安装到当前用户独立目录，新组件为 8192；未改原文件标签、系统权限、驱动或沙箱。用户反馈“窗口已出现”。

最终真实验收 8 项全过，含窗口/导航/缩放/隔离/关闭退出/缺失资源、启动诊断及摘要校验。恢复后的测试路径引号弹窗、被阻止导航的等待、关闭后的测试引用及 DPI 取整断言也已修正，失败日志完整保留。证据 `.local/learning/DES-01/window-acceptance-dpi-verified.log`、window-result.json、window.png；详见本项学习卡。DES-01 engineering_verified / practicing；没有将 GOV-01 或 DES-02—06 标为完成。下一候选 DES-02，未自动开始。

2026-11-23 DES-01 启动定位：收到用户 dev 构建成功截图及“没有出现窗口”的实际失败回执，学习状态改为 practicing（未 learned）。新增开发启动器与阶段记录，提前崩溃现在能显示退出码并保存日志；新增 Windows 临时窗口站探测 `npm --prefix desktop run diagnose`。原生调试结合只读指令/源码定位到 Chromium 创建隔离窗口站的返回值检查，EAX=12，对应 SBOX_ERROR_CANNOT_CREATE_WINSTATION；当前执行会话的独立探测返回 Windows 错误 5（拒绝访问）。虚拟显卡原因未获证实，未改系统权限、驱动或沙箱。启动器和诊断 4 项测试通过，原有真实窗口两项仍失败；用户普通终端的探测待反馈，不能记桌面可用或安装包交付。详情和初始失败见 [本项学习卡](../learning/DES-01-electron-window.md)。

2026-11-20 Electron 实施追加（替代下方此前“仅范围设计”的当前状态，历史保留）：用户在参考项目架构说明后要求继续，当前仅 DES-01 窗口切片。已补齐本项所需静态链路核对，证据 `.local/learning/GOV-01/desktop-prerequisite-baseline.json`（13 处锚点、Python 语法、只读正常/缺失文件/路径恢复）；不将其视为业务运行验收或 GOV-01 用户实操，不更改其他学习答疑记录。

产物：desktop 主进程、精确锁文件、Vue 独立入口、离线导航和真实窗口测试；见 [学习卡](../learning/DES-01-electron-window.md)、[实施计划](DES-01-window-plan.md)、[启动说明](../../desktop/README.md)。界面构建与 Web 构建通过，现有 Web 29 项测试通过；真实窗口 2 项测试失败，Electron 正常 GUI 启动在加载应用前以 0x80000003 退出。下载组件经 SHA256 核对；禁用沙箱的版本查询仅用于诊断，正式代码保留 sandbox/contextIsolation，未使用诊断结果冒充窗口成功。没有产品安装 `.exe`、成功截图、后台托管或付费调用。当前 DES-01 in_progress / awaiting_user_lab，需用户普通终端启动观察协助区分执行会话与本机图形兼容问题；本项验收前不激活 DES-02。

2026-11-20 新需求：用户要求将项目交付为 Windows x64 Electron `.exe`，并询问后续扩展。已核对 client 的 Vue/Vite 入口、开发代理和包清单，当前没有项目自有 Electron 启动或打包实现。新增 [DES-01 桌面交付范围卡](../learning/DES-01-electron-scope.md)，区分窗口、后台接入和安装验收，列出复用代码与后续扩展方式。当前仅范围设计，待确认首版后台部署边界；没有安装依赖、启动应用、生成 `.exe` 或变更业务数据。DES-01 planned；本卡学习 awaiting_user_lab，GOV-01 仍 practicing，原工程前置不变。下一候选为基线确认后的 DES-01，不自动批量实施。

- 当前活动功能子任务：无新增；DES-03.a/.b 已工程验收，等待真实账号与用户练习反馈；其他学习状态独立保留。
- 学习周期：用户要求三周以内，每天 3 小时以上；按 21 天、63 小时安排，概念学习已开始，正式 D1 日期尚未单独记录。
- 排期：[18 次核心学习与 3 天缓冲](../learning/three-week-plan.md)。78 项完整产品待办继续保留。
- 当前学习项：L01 / GOV-01，practicing；主链路概念复述通过，已改为落地方案/生产故障/观测恢复主线，工程场景验证待完成，不再要求逐行代码作业。
- 产品设计入口：[总体方案](00-product-blueprint.md)。
- 需求及依赖入口：[78 项队列](../prd/task-board.md)。
- 学习入口：[开发与实操约定](../learning/README.md)。
- 用户实操回执：已有概念作答，尚无完整正常/异常/独立实验回执，不能标记 learned。

2026-11-20 GOV-01 概念复述里程碑：用户已独立说明 API/Worker/Pi/Harness/存储与页面读取职责，以及证据推理局限，五项概念复述通过。补精确分工为 Python 代码写入、MySQL 持久保存、页面经 API/SSE 读取。现有 DES-01 范围记录和工程前置保留；本轮仍只推进 GOV-01，下一步定位 database.py::upsert_checkpoint 的源码写入目标，等待真实只读输出；未运行服务/数据库/模型，学习仍 practicing。

### 当前有效学习方式：落地与生产问题

用户明确反馈逐行读码过细，要求看具体怎样实现与生产问题。该调整覆盖此前“2—10行带读/找SQL表名/故意读错文件”的必做要求；旧讲解和初始失败已保留到 [历史带读](../learning/archive/GOV-01-code-walkthrough-2026-11-20.md)，未执行作业不补记通过，不将整课记为skipped_by_user。

已重写当前 GOV-01 为组件落地、当前/目标能力边界及“排队久无结果”的证据排查；正常、异常与独立练习改成工程行为观察/恢复推演，并明确推演不是实际运行。同步学习README、模板、18课工程验证目标、每日180分钟结构和技术文档中的授课方式；保留严格七章技术模板、78项工程任务、三周约束及现有DES-01范围记录。本轮仅文档调整，未操作服务、数据或模型，不自动进入下一课。

当前下一步是在GOV-01用状态查询、消费/阶段记录、保存与页面证据区分“真未执行”和“界面滞后”，形成排查与恢复验收；需要环境的真实操作在前置就绪后进行。无需再提交旧SQL定位输出。工程ready/学习practicing不变，不把方向调整当作已完成生产演练。

本次文档验证通过：18课/21天/每天180分钟、78个工程任务、16篇技术专题的七章结构保留；检查100处相对链接有效，GOV任务表连续，历史带读归档可读。检查记录 `.local/learning/GOV-01/learning-direction-checks.json`；以上只验证文档一致性，业务/故障恢复未运行。

GOV-01 带读追加：用户已贴出 analysis_ai 并正确判断编号 abc 无法转整数、不会提交；继续讲解 AnalysisSubmissionService.submit 的媒体归属检查、按媒体/目标/模式复用结果和分派分支。AI 只读核对 submit、goal_digest 和 owned_media_source；未运行服务/模型，不将贴代码视为终端实验通过，学习仍 practicing。

2026-11-18 GOV-01：用户正确指出 owned_media_source 会拒绝另一用户读取已有结果。继续普通任务 `_dispatch` 的 Redis 防重复标记、限流、RocketMQ 发布、Redis 排队通知与 202；静态核对源函数，未运行中间件或模型，学习仍 practicing。下一步先预测重复提交分支，再带读 Worker 领取，不启动后续工程模块。

同日带读继续：用户正确指出重复请求会被 Redis 防重分支 409 拒绝。已讲明 RocketMQ 任务消息与 Redis 状态通知的区别；现在只读核对启用 Worker 后的 consumer.run(handle, ...) → handler(item.message) → processor.process(message)，引入“传入处理函数，收到消息时调用”。未运行消息消费或模型实验，GOV-01 仍 practicing；下一小段为 process 的校验与材料准备。

Worker 入口带读：用户对“尚未消费仍能显示已排队”初答不能，已解释提交服务的通知与消费独立，用户表示继续，未将此记录为独立掌握。当前静态核对 process 的消息格式检查及媒体不存在时 cleanup/return，解释排队与执行间状态可能变化；未运行删除/消费实验或模型。GOV-01 仍 practicing，下一小段待预测后继续上下文准备。

上下文带读：用户正确指出媒体不存在会return，当前继续“无已有分析结果”分支的 VIDEO_CONTEXT → _context → load_context 或 VideoContextBuilder.build → segments。解释 ASR/OCR 材料与分析报告不同，已保存上下文可复用；只读核对源码，未运行视频/模型实验，仍为 GOV-01 practicing。下个判断为相同视频更换目标是否需要重做有效解析材料。

材料存储答疑：用户追问 ASR/OCR 是否文本，已核对 JSON 编码→agent_checkpoints.payload（001_core.sql 声明为 LONGTEXT）→Redis缓存，以及视频/帧对象与引用分离。初次猜测 schema 路径未找到，列文件后定位正确迁移文件；仅静态核对，无真实数据库读写或视频/模型运行。更换目标的复用预测仍待用户独立回答，学习状态保持 practicing。

材料交接带读：已收到用户对 load_context/return cached 的正确解释，材料复用概念作答通过；继续 `{**context, "userGoal": goal}`、默认 pipeline→_pipeline→Pi分支的 VideoAgentHarness.run，解释材料与当前目标组合、Harness入口检查。只读源码、未读取运行配置或调用模型，GOV-01仍practicing，复用实验及完整链路验收未完成。

Harness 调用带读：用户正确回答新字典的目标为“整理自测题”。继续预算检查→签发用户/媒体/有效期许可→PiAgentClient.analyze→预算复查；静态核对 PiCapabilityService、内部搜索校验和本地 POST /agent/analyze 路由。明确 Python 客户端与 Pi 服务边界、当前许可不含 run/attempt 绑定；未读取凭据、未执行分析或越权实验，仍为 GOV-01 practicing。

Pi 三阶段带读：用户正确指出许可不能跨媒体使用，已解释issue/verify。当前沿 /agent/analyze → runStructuredVideoAnalysis → runAnalysis 静态识别Planner/Executor/Critic、Python review回调及“通过或达到轮次上限返回”的条件；明确阶段会话/模型配置与真实请求次数不同。未运行Pi/供应商或替身实验，不标AGT工程验收；GOV-01仍practicing，下一段为返回后的核验与保存。

2026-11-20 GOV-01：用户正确判断达到第二轮上限会携带未通过状态返回。当前继续 Harness 的结构/轮次检查、enforce_critique 与 _supported，以及结构合法但证据未通过时仍可能保存警告的当前路径。强调识别文字匹配不等于语义支持，质量看 critique 而非只看 COMPLETED。仅静态核对，未运行实际/替身模型、数据库或业务验收，学习仍 practicing；下一小段为保存入口。

保存带读：用户正确判断无关引文不足以支持结论，已澄清 invalid/unsupported 不能自动证明语义。继续 state→save_goal_field→MySQL JSON/Redis缓存，以及 Worker _persist→result_to_markdown→media_files.ai_summary；警告由 critique 派生加到事件/状态返回，而非 _persist 写入的 Markdown。仅静态核对，无数据库/缓存/模型运行；GOV-01仍practicing，下一段为页面读取/通知链路。

展示端带读：用户正确回答缓存过期不需要模型，已补充由 MySQL 回退读取而非重启 Worker。当前核对 GET analysis-status 的当前状态读取、GET analysis-events 的当前快照+Redis通知SSE，以及 Vue 的 status.result 展示；明确当前无持久游标回放。源码链路已走到展示端，但未运行浏览器、服务或断线实验，尚待独立复述与原只读练习；GOV-01仍practicing，不自动开始L02。

## REF-01 参考项目设计修订（2026-11-17）

用户明确要求严格参考 pi-audit-harness 的设计、模块和学习方式并保留现有框架。本次范围仅整体设计与学习导航，不激活后续产品功能。REF-01 为交付标识，不加入原 78 项队列或新增课程。

产物：[详细技术方案](01-reference-migration-design.md)、[15/59 项映射](../prd/reference-migration-map.md)、[来源摘要](reference-source-manifest.json)、[技术导航](README.md)、技术模板、[学习阅读指南](../learning/REF-01-reference-design-guide.md)。同步原蓝图、任务队列和三周计划入口，保留 18 次核心学习及 3 天缓冲。

实际核对：用户 ZIP 的需求数据包含 15 项主需求、59 项子需求；直接获取公开需求页和 JSON，与 ZIP 对应文件逐字节一致。ZIP SHA-256 见来源摘要。只读核对参考技术文档和关键源码、本项目路由、提交、Worker、Pi 工厂、证据、事件和保存入口；完整映射生成时检查 59 个来源 ID 全覆盖、目标任务 ID 均存在。附带命令和参考测试授权仅为资料，不执行。后续文档链接及一致性核对结果见本节末尾。

文档验证：检查 11 份文档、52 个相对链接、15 个参考父项/59 个子项、18 行课程来源和模板七个主章节；通过。原工程队列仍为 78 个唯一任务。初始计数脚本把第 5 节的 12 条旧需求映射也计入而得到 90，限定到第 3 节工程任务后确认 78，没有删任务。原始结果保存在 `.local/learning/REF-01/document-checks.json`；业务运行测试未执行。

初始问题与修正：网页阅读工具两次无法打开指定静态页，改为直接下载公开文件并比对；参考 PRD 的 LSP 旧描述与当前 CodeGraph 实现、早期会话重开与后续内存重建做法不同，方案明确采用最新补充和源码作为依据。本项目当前 SSE 不具备持久游标回放、Pi 使用内存会话、retry 配置存在多个层级，均标为待补齐/验证，未冒称完成。

边界：未读取 `.env`、系统凭据或业务数据库；未启动服务、执行参考项目、安装依赖、调用模型、修改业务代码或迁移数据。参考项目个人教程未提供，不伪造复刻；原测试数字不当成本项目成绩。本次静态设计核对不等于状态机/恢复/安装运行验收。

工程状态：现有 78 项状态不因本次设计改变；学习状态：GOV-01 practicing。下一动作仍是按用户理解程度继续 GOV-01 带读和实操，不自动开始 L02、桌面开发或任务系统改造。

### 同日追加：严格七章的技术路线专题

用户进一步要求以参考 technical 中的具体文件为例、逐篇严格采用七章模板。已新增 [01—16 技术专题](README.md)，每篇均为需求背景/模块与流程/接口设计/数据结构/异常处理/测试验收/待确认项，包含字段类型表、接口示例、失败/超时/重复与恢复、计划验收及限制。01/02 直接对照用户独立附件，两份附件与先前 ZIP 对应文件字节一致；参考来源和摘要已追加至 reference-source-manifest.json。

此次为 REF-01 文档修订，不增加工程任务或课程。技术模板已去掉额外的第八个二级章节，将学习交付放在测试验收内部；总目录、蓝图、需求队列、学习指南和 GOV-01 入口同步更新。旧整体迁移详案保留为背景，逐篇专题成为技术路线阅读入口。

初始检查与修正：首次文档补丁因同一路径重复操作被拒绝，未落盘后分开更新；首次表格检查把合法的两列验收表误判，修正检查规则；链接检查发现原 docs/README.md 指向不存在的 code-learning-roadmap.md，已将该入口替换为本次架构带读。没有因此修改业务代码或补造缺失旧教程。

本轮运行边界：只读源码和参考资料、编写文档、结构/链接检查；未启动服务、执行参考命令、读取凭据、调用模型或迁移数据。GOV-01 仍 practicing，其他工程状态保持；专题中的目标接口/恢复/桌面能力均不是已完成声明。最终文档检查结果记录在 `.local/learning/REF-01/technical-series-checks.json`。

最终检查通过：16 篇专题及 1 份模板的二级章节与用户指定七章逐字、逐序一致，17 份均含字段/类型/说明表；16 个 JSON 示例可解析；24 份相关文档中 101 个相对链接有效；78 个工程任务编号和 59 项参考映射完整保留。以上是文档检查，不是业务测试成绩。

## GOV-01 历史答疑

2026-11-16 GOV-01 学习答疑：用户不理解阅读入口，认为任务全部由 Pi Agent 完成。已静态核对 Web 提交、API/队列、Worker、Pi、业务证据检查和持久化职责，在 GOV-01 学习卡增加零基础示例及一个判断练习。本轮仅答疑与材料修正；未执行完整基线实验，GOV-01 工程仍为 ready，学习尚无实操回执，不标 learned。未启动服务、读取 `.env` 或调用模型；下一动作是在本项继续分步讲解及只读练习，未开始后续任务。

同日追加：已收到用户流程复述及排队问题作答，学习状态调整为 practicing，尚未收到终端实验回执。针对用户“代码看不懂、三个实验用途不清楚”，将 A 改为单 API 入口带读，B 补充每条命令用途，C 改为中文证据判断后再带看代码；完整架构基线验收未完成。只读复核路由和任务消息字段，未启动服务、调用模型或执行故障注入。

## 本轮实际完成

前期规划完成参考公开文档核对、现有需求范围修订、桌面/数据/异常/MCP/Skill 设计、子任务分解、学习模板和项目工作约定，并检查文档链接、任务唯一性及依赖闭环。当时没有安装桌面依赖、修改业务代码、执行数据库迁移、调用付费模型、构建安装包或发布。此次名称维护的实际改动与验证单独记录如下。

新增用户约束：在正式开始前限定学习三周以内；最初回复每天约 2 小时，随后更正为每天 3 小时以上。当前以每天 3 小时基线为准。已增加 21 天学习计划并缩小本周期工程范围，未因此将任何课程、用户实验或产品功能标记完成。

## NAME-01 项目名称维护

按用户明确要求将项目正式名称统一为 `pivideo-harness`，同步界面、文档、服务展示信息及包元数据。历史数据命名空间、实际目录和远端 URL 保留，未操作部署迁移或远端仓库改名。本次不推进 L01，不代表用户已完成实操。

学习材料：[NAME-01 名称与运行身份](../learning/NAME-01-project-name.md)。工程状态为 engineering_verified；学习状态为 awaiting_user_lab。

本次实际检查：Web `npm run build` 通过；Pi `npm run typecheck` 通过；扩展 `node --test` 共 54 项通过、0 失败；包元数据与锁文件名称一致；扩展 JSON、Web 品牌及后端修改文件的 Python 语法检查通过；源代码/文档范围未残留旧展示品牌。未运行浏览器人工验收、真实视频或付费模型。已有截图中的旧图像文字不属于可编辑文本更新。

## 两套状态

工程：`planned → ready → in_progress → engineering_verified`；发现缺口用 `blocked` 记录具体依赖或用户决策。已有代码初始只记 `code_present_unverified`。

学习：`not_started → awaiting_user_lab → practicing → learned`；未完成时保留观察或问题，不为追求进度填“通过”。用户明确跳过时用 `skipped_by_user`，与 learned 区分。

## 任务记录

| 任务 | 工程状态 | 学习状态 | 本次证据 | 下一动作 |
| --- | --- | --- | --- | --- |
| GOV-01 | ready | practicing | 主链路概念复述完成，按用户要求转向落地与生产问题；未运行实际恢复实验 | 用“排队久无结果”做证据排查，独立提出恢复和验收；不再要求SQL定位 |
| DES-01 | engineering_verified | practicing | 用户确认窗口出现；普通用户安装已校验运行组件后 8 项全过，真实截图/失败/恢复记录保留 | 本项用户导航与独立排查练习；DES-02 仅下一候选，未交付安装包 |
| DES-02 | engineering_verified | awaiting_user_lab | 固定方法/来源/参数/回执/超时已验收，桌面 10 项全过，真实替身异常恢复有记录 | 用户点击检查及隔离异常实验；真实后台仍待 GOV-02 与 DES-03 |
| DES-03 | in_progress（.a/.b 已验收） | awaiting_user_lab | 后台/内存账号/列表及已有分析读取已接通，桌面 26 / Python 46 项通过；个人账号未验收 | 用户真实账号与原目标/模式实操；父任务完整环境/后续能力仍按前置记录 |
| DES-06（仅安装包切片，非整项） | engineering_verified（切片） | awaiting_user_lab | 完整工作台安装包生成，隔离安装/启动/卸载与内置后端冒烟通过；未签名 | 用户亲手安装并跑一条真实任务；DES-06 整项仍依赖 UX-01、QA-05 |
| 其余 74 项 | planned | not_started | 仅需求和依赖规划；CFG-01 有本次最小接线证据，未整项标完成 | 按前置选择，不批量启动 |

## 每项实施后追加的记录格式

```text
任务 ID / 日期：
前置及本次范围：
工程产物与文件：
运行环境和版本：
验证命令、结果、证据位置：
初始失败与修正：
模拟 / 真实依赖 / 付费调用的边界：
学习文档和实验：
工程状态 / 学习状态：
用户观察、独立练习与自测：
已知限制、回退办法：
下一项候选（尚未开始）：
```

当前工作目录未检测到 Git 元数据；实施前先确认版本管理来源。不能虚构 commit、分支、PR 或远端验收记录，不在本轮自动初始化或推送仓库。
