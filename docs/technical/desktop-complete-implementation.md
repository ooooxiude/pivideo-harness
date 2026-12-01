# 完整桌面端实施与验收清单

2026-11-23：用户明确要求“不按照学习计划，先把桌面端一下全部实现完”。本轮覆盖此前单任务/按课等待的节奏限制；一次完成现有 Web/后端能力的桌面集成、运行配置、进程管理和 Windows 安装交付。不将78项未来产品能力冒充已经实现。学习回执不作为本轮开发前置，不自动标 learned。

## 统一方案与边界

复用现有 Vue App.vue、上传恢复和分析工作台，不再逐项复制简版页面。Electron 默认打开完整工作台；原 DES 预览仅留作回归。现有业务API仍由FastAPI提供，桌面主进程用固定业务动作注册表访问，内存持有令牌；页面不拿真实 Bearer、不指定任意 URL/本机路径。媒体通过会话作用域的不透明协议地址回放，支持Range，原签名地址不下发页面。

上传继续复用5MiB分片与进度恢复，IPC传用户选择的分片字节，不传任意磁盘路径。任务进度可用固定状态轮询生成现有事件契约，断线恢复只读状态。主动提交/转写/追问/修订才执行业务，自动验收用本机假模型和隔离数据，不发真实付费请求。

运行管理区分外部已存在API与应用自有子进程；只停止自己启动的进程。设置保存在当前用户目录，模型Key由系统加密存储、不回显、不随包交付；保存不测试外部模型。现有MySQL/Redis/MinIO/MQ/Qdrant仍作为外部依赖明确显示，安装器不擅自安装Docker或迁移业务库。

## 并行边界与接口

1. **业务网关**：新增 desktop/workspace-gateway.cjs 和独立测试。createWorkspaceGateway({baseURL, allowedMediaOrigins?}) → invoke({action,params,body}) 返回 {ok,status,data,error}；dispose；fetchMedia(request) 返回 Response；prepareAnalysisExport({mediaId,goal,mode}) 返回 {snapshot,isCurrent}；downloadAudio({id}) 返回 Response。业务动作：session/login/register/logout、mediaList/playback/deleteMedia/initUpload/uploadStatus/uploadChunk/completeUpload/uploadURL、route/submit/status/plan/evaluation/trace/getFeedback/feedback/revise/evidenceSearch/followUp/transcribe/transcriptionStatus。固定参数校验、迟到401隔离、JSON/字节上限、媒体资源清除。
2. **运行与配置**：新增 desktop/runtime-manager.cjs 和独立测试。createRuntimeManager({app,safeStorage,baseURL,resourcesPath?,workspaceRoot?}) → invoke({action,body?})（status/start/stop/readSettings/saveSettings/doctor），dispose。回执 {ok,data,error}。不得改 main/preload/前端；提供字段和接线说明。
3. **构建与交付**：新增 desktop/packaging/、scripts打包脚本及配置，独立打包目录与后端可执行入口。生成可审查 Windows x64 安装包，独立目录验证；不删除业务数据，不签名冒充可信发布。避免修改现有package.json/main/preload直到主集成者接线。
4. **主集成**：完整App入口、desktopApi适配、分片字节转换与任务事件轮询、设置界面、保存报告/音频、主进程IPC/自定义媒体协议及退出清理。旧预览测试使用专用入口标记，保留已有验证。

## 完整工作台验收矩阵

- [ ] 登录/注册/退出/失效，真实令牌不进入页面存储；搜索与空列表。
- [ ] 文件选择/拖放、分片上传/恢复、链接导入、删除及列表刷新。
- [ ] 授权播放、时间戳跳转、地址失效处理，Range响应。
- [ ] 四种分析模式/自动路由、提交、进度/重连、原目标结果回看。
- [ ] 转写、计划/评估/轨迹、证据检索、追问、反馈与修订。
- [ ] Markdown报告、音频另存、取消和失败恢复。
- [ ] 后台状态/检查、自有服务启动/停止、外部服务不误杀；模型配置保存加密。
- [x] Windows安装包生成、独立安装/启动/卸载与用户数据保留说明（安装包层面已验收；DES-06 整项仍依赖 UX-01/QA-05 与真实任务验收）。
- [ ] 单元/集成/完整Electron工作流与构建验证；已执行/替身/真实外部未验证分别记录。

当前先前证据：简版桌面34项测试通过；Markdown原生保存通过，取消自动化未完成，不冒充原生取消验收。后续统一记录本轮实际结果，保留先前失败。

## 本次安装包交付记录（2026-11-23）

- 产物：可用安装包在 `C:\path\to\downloads\pivideo-harness-0.1.0-windows-x64-setup.exe`，162,663,410 字节；SHA-256 `c479a16eb74cda8479c19a5dbece05150b022b27857813fc7da2648ca541da59`，与同名 `.sha256` 一致；备份 `%LOCALAPPDATA%\pivideo-harness-setup\`。
- 安装失败根因：项目目录由沙箱写入，构建出的 setup 带 `Low Mandatory Level` 低完整性标签；直接运行会以低完整性启动，无法写入 `%LOCALAPPDATA%\Programs` 或关闭普通进程，表现为“pivideo-harness 无法关闭”或静默退出（退出码 0/2 且无文件）。把 setup 复制到桌面根目录或 `%LOCALAPPDATA%` 后，新文件为正常完整性，安装成功。`icacls` 可复核是否仍有 `Mandatory Label\Low Mandatory Level`。
- 当前已从桌面副本静默安装到 `%LOCALAPPDATA%\Programs\pivideo-harness`，注册项与开始菜单快捷方式存在；已用 Playwright 启动确认完整工作台正常。
- 打包命令：`node scripts/package-win.mjs --reuse-backend`。按用户要求未重新构建前端/后端；复用 20:47 已通过冒烟的内置后端产物，前端产物由当前源码在同一轮构建。
- 包内容：`resources/app.asar` 含完整工作台入口（`App-Bwo0Jjh9.js`、`App-DEON766N.css`）、`DesktopSettings` 所属模块和全部主进程模块；`resources/backend` 含 `pivideo-harness-backend.exe`、`yt-dlp.exe` 与 `_internal`；另有项目 LICENSE。
- 隔离验证：`desktop/packaging/verify-install.ps1` 静默安装到 `%LOCALAPPDATA%\pivideo-harness-install-check\check-…`，安装器退出码 0，内置后端冒烟通过；用 Playwright 从已安装 exe 启动，窗口标题 `pivideo-harness`、URL 指向 `app.asar/dist/desktop.html`，完整工作台可见且无页面错误，截图 `.local/learning/DESKTOP-FULL/final-install/installed-window.png`；卸载后注册项/程序文件移除，`profile/retain-check.txt` 保留。
- 测试限制：本会话沙箱禁止管道子进程，`node --test` 直接运行时 17 个文件级用例均以 `spawn EPERM` 失败；改用 `--test-isolation=none` 后 53 通过、18 失败，失败均可追溯到同一沙箱限制（11 项直接 EPERM，7 项 runtime-manager 因注入的 fake 子进程无法启动），未发现业务断言回归，但不能宣称测试全部通过。安装包内的真实启动与后端冒烟是本次独立证据。
- 已知限制：未做 Authenticode 签名，未设置应用图标；未使用个人账号完成真实上传/分析；MySQL、Redis、MinIO、RocketMQ、Qdrant、FFmpeg、Tesseract 和模型服务不在包内。

