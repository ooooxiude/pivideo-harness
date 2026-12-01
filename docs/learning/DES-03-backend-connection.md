# DES-03.a：接入真实后台与账号视频列表

## 任务卡

- 日期：2026-11-23。用户要求“直接接入后台，加功能连接”，本次按一个业务闭环交付，不先另开环境教学任务。
- 关联：M02 / DES-03 的 `.a` 连接切片，含 CFG-01 的最小内存会话接线。DES-03 原父任务的完整环境前置保留；不将 GOV-02、CFG-01 整项或 L06 课程自动标完成。
- 前置：DES-02 已工程验收；本次补做与账号/列表相关的 Python、FastAPI、端口、MySQL、Redis 核对，结果记录在下文。
- 产物：真实后台在线/业务依赖就绪提示，已有账号登录/退出，读取/刷新自己的视频列表，断线重试、失效清空和旧会话响应隔离。
- 本切片工程状态：engineering_verified；学习状态：awaiting_user_lab。真实账号登录与用户独立实验待回执。
- 不在本切片：上传、播放、分析提交、模型调用、后台子进程托管、持久凭据与 NSIS。原有 Web 和业务存储继续保留。
- 实验：真实 FastAPI/MySQL/Redis 的只读状态核对；真实 FastAPI 路由配隔离仓库的账号联调；无真实测试账号创建、无模型请求或付费调用。
- [实施计划](../technical/DES-03-backend-connection-plan.md)；个人证据 `.local/learning/DES-03/`。

交付复核（2026-11-23 19:37）：此前成功后，已有 mysql/redis 容器停止，真实 API 仍在线但 readiness=false。重新启动同一容器后，两项均 healthy 且 readiness=true；重新构建并打开桌面，启动日志已到 WINDOW_VISIBLE，窗口保留给用户。没有使用个人账号代替用户登录。当前快照见个人证据 delivery-status.json，不能保证电脑重启后服务自动运行。

## 场景、落地方案与取舍

本次验证的工程行为是“桌面真正连接已有 API，并用账号身份读取自己的视频”。

三个状态分别观察：

1. 桌面连接正常：页面能调用主进程，沿用 DES-02。
2. 后台在线：实际 GET `/health` 返回现有信封 code=0,data=UP。
3. 账号/视频列表依赖就绪：GET `/health/ready` 只检查 MySQL 结构可读和 Redis PING，不宣称 MinIO、MQ、Pi 或模型就绪。登录和列表成功还需要正确的个人账号与业务请求验证。

采用固定桌面方法，HTTP 请求放在主进程。页面只得到投影后的用户和列表，不得到 Bearer token、文件路径或封面私有 URL。没有为连接功能重写 Vue/后端或换数据库，也没有把原 Web 页面直接加载进来绕开桌面认证边界。

当前令牌仅在主进程内存，关闭应用后需重新登录；未加入凭据持久化。退出先清空本机身份，再尝试后台撤销；若请求失败，提示“已在本机退出，后台会话撤销未确认”，不伪装远端一定完成。网络超时只表示停止等待，不证明服务端没有收到请求。

## 模块、数据流与定位入口

```text
DesktopBackend.vue：后台状态 / 登录表单 / 刷新与退出
 → preload.cjs：固定 backendStatus、login、logout、listMedia
 → backend-bridge.cjs：登记窗口 + main frame + 固定页面 + 参数白名单
 → backend-client.cjs：主进程 HTTP / 内存身份 / 会话 revision
 → FastAPI /health、/health/ready、/user/login、/user/logout、/media/list
 → 现有账号与媒体服务 → 原有 MySQL / Redis
```

主进程默认只访问 `http://127.0.0.1:8000`；启动时可用 `PIVIDEO_BACKEND_URL` 改为同一回环主机的另一端口。拒绝外部主机、非 HTTP、URL 凭据、额外路径/query/fragment，页面没有修改地址的接口。HTTP 不跟随重定向，响应上限 1MiB，单请求 4000ms；状态检查含两个请求，preload 总截止时间 10000ms。健康桥接仍为 1500ms。

公开方法（均需 protocolVersion=1，禁止额外字段）：

| 方法 | 额外输入 | 成功数据 |
| --- | --- | --- |
| backendStatus | 无 | reachable、readiness、checks、user |
| login | username、password | 仅 user 的 id/username/nickname |
| logout | 无 | user=null、revocation=confirmed/unconfirmed |
| listMedia | 无 | user、items；每项仅 id/filename/status/uploadTime |

没有通用 request/invoke、用户自选 userId、任意 SQL 或文件接口。401 只清除仍对应原请求的会话；旧 401 不清新登录。退出挡住迟到登录，迟到登录产生的未使用会话会尝试撤销。列表最多 1000 条，不把当前无分页接口包装成无限查询能力。

定位文件：

- `desktop/backend-client.cjs`：受限 HTTP、固定路由、响应大小/超时、令牌与 revision。
- `desktop/backend-bridge.cjs`、`health-bridge.cjs`：复用来源校验，注册固定业务方法，异常说明脱敏。
- `desktop/preload.cjs`：严格请求/返回 DTO，未知字段不透传，不向渲染页传令牌。
- `client/src/DesktopBackend.vue`：登录、列表、退出与过期/恢复界面；原 `App.vue` 的 Web 请求不改变。
- `server-python/app/readiness.py`、`main.py`：新增只读 `/health/ready`，只返回检查名称和布尔结果，不返回连接配置或原始异常。

## 改动、取舍与 AI 验证

实际环境：Node 命令行 24.19.0，Electron 45.4.1 / Node 24.22.3，现有 Python 虚拟环境的 FastAPI 0.162.0 / Uvicorn 0.54.0。没有升级这些依赖。

| 已执行事项 | 真实结果与边界 |
| --- | --- |
| 初始环境 | 8000 拒绝连接；MySQL/Redis 只读检查失败，Compose 中原有容器停止，既有数据目录及镜像存在 |
| 真实依赖恢复 | 仅 `docker compose up -d --no-deps --pull never mysql redis`，复用原数据，不拉新镜像、不改命名空间、不迁移或清空业务数据 |
| 真实 API | 用现有 Python 启动 FastAPI，ANALYSIS_WORKER_ENABLED=false；更新只读就绪路由时仅重启本次自建 API。当前 API、MySQL、Redis 保留运行，未启动 Pi/MQ/视频消费 |
| 真实在线/就绪核对 | `/health` 200/UP；`/health/ready` 200，scope=account-library、ready=true，mysql/redis 均 true；真实 Electron 也显示业务就绪，用户为 null，未用真实账号登录 |
| Node HTTP/会话检查 | loopback 限制、真实 HTTP 登录/列表/退出、投影无 token/路径、重定向/坏 JSON/超大响应/超时、旧 401、新旧账号、迟到登录撤销、TCP 断开重连、依赖未就绪和旧 API 无 readiness 路由均通过 |
| 真实接口+隔离账号联调 | 原 FastAPI 登录/退出/媒体路由配内存仓库，不接业务库；真实 Electron 完成错误密码、正确登录、显示隔离视频、导航恢复、服务不可用/重连、过期清空、重新登录和退出 |
| 桌面全部测试 | `npm --prefix desktop test`：20 通过，0 失败，0 跳过 |
| Python 相关回归 | readiness、原 media_list、doctor 共 16 通过；有 1 条现有 Starlette/httpx 弃用警告，未为此擅自升级依赖 |
| 构建 | 桌面和 Web 原入口构建通过；Web 业务功能未在本次重新全量人工验收 |

初始失败保留：backend-client 未实现时 5 项失败；readiness 未实现时 2 项失败（工具输出）；联调的测试依赖最初返回对象而路由需要工厂，导致 500，修正测试替身工厂后通过。初次 UI 等待中窗口被关闭，不能将它单独当产品根因；后续显式读取错误提示才定位到工厂问题。切换指南返回后列表未自动恢复的回归测试失败，修复后由主进程身份恢复并重新读取列表，过时响应有 epoch 防护。

证据：backend-red.log、backend-first-run.log、ui-first-run.log、ui-second-run.log、ui-debug.json、ui-third-run.log、navigation-red.log、desktop-tests-final.log、python-tests.log、ui-result.json、real-backend-status.json。`library.png` 是**隔离账号样例**，`real-backend.png` 是**真实后台、尚未登录**；两者不混为真实个人视频操作。

未执行：真实个人账号登录/数据列表验收、上传/播放/付费分析、完整后台托管或安装包。当前闭环通过不等于完整 CFG-01、GOV-02、HAR/QA 或 DES-03 父任务所有环境范围已验收。

## 实验 A：用户亲手跑通

当前本次会话已启动 API 与 MySQL/Redis。关闭旧桌面窗口，在项目根目录运行：

```powershell
npm --prefix desktop run dev
```

预期（等你的实际回执）：工作台显示“后台已连接，账号与视频列表服务就绪”；在账号/密码输入框使用**已有后台账号**登录，列表显示你已有的视频，或明确的“当前账号暂无视频”。切换使用指南再返回，刷新列表，最后退出，列表应清空。账号密码只在应用里输入，不贴进聊天。

若将来 API 已停止，需要在独立 PowerShell 从项目根目录手动启动（当前无需再开第二个 8000 实例）：

```powershell
docker compose up -d --no-deps --pull never mysql redis
$env:ANALYSIS_WORKER_ENABLED = 'false'
.\server-python\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir server-python --host 127.0.0.1 --port 8000
```

这是现有服务的手动启动，不是 Electron 子进程托管；关闭桌面不会误杀它。尚无账号时使用原有账号流程，当前桌面没有新增注册或找回密码功能。

## 实验 B：隔离失败与恢复

不停止刚启动的共享服务、不改真实账号。在项目根目录执行：

```powershell
npm --prefix desktop run build
node --test desktop/tests/backend-ui.test.mjs desktop/tests/backend-client.test.cjs
```

预期共 9 项通过（1 个真实路由 UI 联调 + 8 个 HTTP/会话检查）。测试会在随机端口创建自己的 FastAPI 和 HTTP 替身，假账号只存在该进程内存；内部控制路径仅存在测试进程。它制造错误密码、503、401、TCP 关闭、迟到回执，并恢复同一测试连接。失败后不要关闭所有 Electron 或清空数据库；检查 `.local/learning/DES-03/` 的测试错误与当前 profile。

观察：真实 TCP 断开由 Node HTTP 测试验证；界面中 503 不可用/恢复由真实 FastAPI 路由测试验证。两类证据分别记录，不把 503 伪称为 UI 物理断网测试。

## 实验 C：独立排查或改进

现象：`/health` 返回 UP，界面却提示“后台在线，业务依赖尚未就绪”。在不重装数据库、不上传视频的约束下，选择应先看哪个状态接口或脱敏检查，并说明为什么不该直接重新提交分析。之后通过本项状态按钮确认恢复；未实际执行时只记录判断，不写“已恢复”。

## 自测与回执

1. 为什么桌面通信、API 在线、账号列表就绪与视频分析可用是四件事？
2. 为什么列表不允许页面传 userId，为什么 token 留在主进程？
3. 退出后旧请求迟到，怎样避免它把旧账号重新显示回来？

按 [回执模板](README.md#用户完成回执) 提交界面观察。当前 awaiting_user_lab，不把隔离测试登录视为你的真实账号已验证或学会。

## 排错、清理和参考

- 没有登录表单：关闭旧窗口，使用 dev 重建；start 只打开已有构建。
- 后台离线：先确认 8000 的实际 API 进程，勿把桌面健康成功当后台在线。
- 在线但未就绪：查看 `/health/ready` 中 mysql/redis 的布尔值，连接配置只在本机查看，不贴凭据。
- 账号或密码错误：仅在应用中核对已有账号；不会把 token、原始后台错误或私有路径透传到页面。
- 后台会话撤销未确认：本机已经退出，远端撤销可能没有完成，不把网络超时当成功凭据。
- 清理只涉及本次自己的测试目录/进程。真实 API 和 mysql/redis 为当前连接保留运行；不批量杀进程或清数据。

原始资料：[现有后端说明](../../server-python/README.md)、[Node 24 HTTP](https://nodejs.org/docs/latest-v24.x/api/http.html)、[Electron 安全建议](https://www.electronjs.org/docs/latest/tutorial/security)。代码和返回结构在本次实际核对，未复制参考项目的审计业务或数据库版本。

下一项候选：根据用户反馈选择已有结果读取或视频导入的单个切片，仍需核对对应工程前置。未自动接通分析，也未生成安装包。
