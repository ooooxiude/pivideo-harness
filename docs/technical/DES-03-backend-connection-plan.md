# DES-03 后台与只读业务连接切片

日期：2026-11-23。用户明确要求“直接接入后台，加功能连接”，本次以 DES-03.a 端到端切片接通后台存活、已有账号登录/退出、当前用户视频列表。将 CFG-01 的最小内存会话连接合入当前切片，完整认证/凭据持久化仍单列；不批量实现上传、分析、播放或发布。

## 前置与实际环境

- DES-02 已工程验收。必要环境核对在本次接线内执行，不把它当作 GOV-02 课程或全部环境验收。
- 起初 127.0.0.1:8000 未监听；已使用现有 Python 虚拟环境启动实际 FastAPI，ANALYSIS_WORKER_ENABLED=false，/health 实际返回 code=0,data=UP。
- MySQL/Redis 只读检查初期失败；现有 Compose 容器均停止，现有数据目录和精确镜像存在。仅启动本次需要的已有 mysql/redis，--pull never，不清数据、不迁移、不启动消费/模型。
- 默认后台是 http://127.0.0.1:8000；可由主进程启动环境 PIVIDEO_BACKEND_URL 改为另一个本机 IPv4 端口，拒绝外部地址、凭据、路径、query、fragment。页面不能自行指定请求 URL。

## 成果与边界

一个工作流：主进程请求 /health → 页面显示在线/离线/超时 → 用户通过固定 login 输入已有账号 → 主进程内存持有 Bearer → 固定 /media/list 读取列表 → logout 撤销会话并清空本地状态。

GET /health 仅证明 API 响应，不宣称全部依赖/模型就绪。真实账号凭据由用户在应用中输入，不在聊天索取、不读取或猜测账号。不创建真实测试用户，不调用视频分析。

请求只允许 backendStatus、login、logout、listMedia 四个固定方法；均验证版本、来源窗口/main frame/固定页面、请求字段和回执。超时 4000ms，主进程限制 HTTP 响应大小、不跟随重定向；preload 的截止时间略长于网络截止时间，避免用户重复等待。错误回执固定并脱敏。

令牌仅主进程内存，不返回渲染页或写入磁盘。登录/退出使用会话 revision，旧登录或列表晚到不能恢复旧账号/覆盖新账号；旧 401 不清除新登录。HTTP 超时不代表服务器完全没收到登录/退出，保持明确结果。

## 文件计划

- desktop/backend-client.cjs：固定 loopback HTTP、限定响应、脱敏 DTO、内存会话与 revision；不成为通用代理。
- desktop/backend-bridge.cjs：固定 IPC、参数/来源校验，将窗口会话绑定本窗口生命周期。
- desktop/preload.cjs、main.cjs：公开固定业务方法，继续保留原 healthCheck；不公开 token 或任意 channel。
- client/src/DesktopApp.vue 或单独的 DesktopBackend.vue：在线状态、登录/退出、刷新视频列表、空/错误/失效状态；不加载原 Web App 绕过桌面认证边界。
- 测试：本地 HTTP 替身验证网络/会话竞争；真实 Electron 验证 UI；真实 FastAPI 加隔离依赖验证现有接口，不使用业务库造样例。
- 学习交付 docs/learning/DES-03-backend-connection.md，个人证据 .local/learning/DES-03/。

## 验收步骤

- [x] 先写受限地址、真实 HTTP、正常/401/超时/重定向/坏响应与旧会话竞争测试，执行初始失败。
- [x] 实现固定连接、内存身份和界面；桌面共 20 项通过，含真实 FastAPI 路由配隔离仓库的 UI 联调。
- [x] 真实 /health 与新增 /health/ready 已验证，mysql/redis 均就绪；真实 Electron 已连接该 API，未用个人账号登录。
- [x] 更新任务映射/进度/学习卡，不将 CFG-01 整项、GOV-02 课程或后续功能标完成。

实现补充：新增 server-python/app/readiness.py 和 /health/ready，只检查账号/列表所需 MySQL 与 Redis；并发只读检查，不返回连接配置。preload 业务截止时间为 10000ms，以容纳状态请求的两个 4000ms HTTP 截止时间。Token、私有路径与封面 URL 不进入渲染 DTO。

当前工作区无 Git 元数据，不创建或虚构提交。官方依据：[Node HTTP](https://nodejs.org/docs/latest-v24.x/api/http.html)、[Electron 安全建议](https://www.electronjs.org/docs/latest/tutorial/security)。
