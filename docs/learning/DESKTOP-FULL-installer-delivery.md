# DESKTOP-FULL：生成包含完整工作台的 Windows 安装包

## 任务卡

- 需求和前置：用户已完成 Electron 桌面端与完整工作台代码，要求生成最终 Windows x64 `.exe` 安装包。对应交付切片为 DES-06 的“安装包生成、独立安装/启动/卸载”部分；DES-06 整项仍依赖 UX-01、QA-05 与真实任务验收，未整项标完成。
- 当前要解决的问题：把现有 Electron 壳、Vue 完整工作台、PyInstaller 内置后端和 yt-dlp 打成可安装、可启动、可卸载的单文件 NSIS 安装包，而不是交付开发依赖中的 `electron.exe`。
- 本次范围与交付：仅打包与验收，不新增业务功能。按用户要求“不需要重新构建”，复用已构建并冒烟通过的后端，前端产物由当前源码生成后直接打包。可用安装包为 `C:\path\to\downloads\pivideo-harness-0.1.0-windows-x64-setup.exe`，备份在 `%LOCALAPPDATA%\pivideo-harness-setup\`；项目目录里的副本带低完整性标签，不能直接运行。
- 工程状态：engineering_verified（安装包切片）。
- 学习状态：awaiting_user_lab（等待用户亲手安装、打开并完成一次自己的操作）。
- 实验模式和费用：本机真实安装 + 本机内置后端冒烟 + Playwright 启动真实安装版；不调用模型、不使用个人账号、不产生付费请求。

## 场景、落地方案与取舍

用户拿到一个 155 MiB 左右的安装文件，双击后按当前用户安装，桌面出现 `pivideo-harness`，打开即是完整工作台：本地文件/链接导入、登录注册、分析模式与目标、结果面板、运行设置。应用自带 Electron、FastAPI 后端和 yt-dlp，因此目标机不需要 Node.js 或 Python；但 MySQL、Redis、MinIO、RocketMQ、Qdrant、FFmpeg、Tesseract 和模型服务仍按项目原有部署由用户提供。

落地方案分三层：

1. **Electron 壳**：`desktop/main.cjs` 创建窗口，加载 `dist/desktop.html`；`client/src/desktop-main.js` 在非预览模式动态加载完整 `App.vue`，旧的 `DesktopApp.vue` 只在 `PIVIDEO_DESKTOP_PREVIEW=1` 时用于回归。
2. **打包配置**：`desktop/packaging/electron-builder.mjs` 用固定 Electron 45.4.1 目录、asar、`extraResources` 内置后端，NSIS 选择 `oneClick:false`、`perMachine:false`、允许改目录、卸载不删应用数据。
3. **后端可执行**：`desktop/packaging/backend.spec` 用 PyInstaller 收集 FastAPI 入口、MySQL 驱动数据和 yt-dlp 子模块，输出 `dist/backend/`；`scripts/package-backend.mjs` 构建后跑冒烟，`scripts/package-win.mjs` 再校验 Electron ZIP 哈希并调用 electron-builder。

取舍：不在安装器里安装 Docker、不迁移业务库、不写入模型密钥；这样做避免安装包变成数据库迁移工具，也避免把用户凭据带进制品。代价是首次使用仍需用户配置外部依赖，安装成功不等于分析链路就绪。

生产中最常见的故障是：安装被 SmartScreen 拦截（未签名）、端口 8000 被占用、外部 MySQL/Redis 未启动、模型配置缺失。观察入口是“运行设置”和内置后端 `doctor --json`；恢复分别是选择“更多信息→仍要运行”、停止占用进程或改端口、启动依赖、在设置中保存模型配置。

## 模块、数据流与定位入口

- 完整工作台入口：`client/src/desktop-main.js` → `client/src/App.vue`；构建后进入 `desktop/dist/assets/App-*.js`。
- 窗口与 IPC：`desktop/main.cjs` 注册 `desktop:workspace:v1`、`desktop:artifact:v1`、`desktop:runtime:v1`、`desktop:health:v1` 与固定后端方法；`desktop/preload.cjs` 只暴露受校验的接口。
- 业务网关：`desktop/workspace-gateway.cjs` 固定动作表、内存令牌和媒体协议；`desktop/runtime-manager.cjs` 区分外部 API 与自有子进程。
- 打包：`desktop/scripts/package-win.mjs` → `desktop/packaging/electron-builder.mjs`；内置后端来自 `.local/learning/DESKTOP-FULL/packaging/dist/backend/`。
- 安装器进程检查：`desktop/packaging/installer-overrides.nsh` 停用默认的 `customCheckAppRunning`，避免在特殊目录把安装器自身误判为应用；运行安装包前仍应先退出旧版。
- 正常路径：安装包 → `resources/app.asar` 加载窗口 → preload 暴露 `window.pivideo` → 工作台经主进程访问 `127.0.0.1:8000`。
- 失败路径：内置后端缺失/端口占用/依赖未就绪 → 运行设置为失败态并给出诊断项；窗口仍可打开，不因后端离线白屏。

## 改动、取舍与 AI 验证

本次没有改业务代码，只更新 README 与交付记录。实际执行：

1. `node scripts/build.mjs`（`desktop/`）：31 个模块转换成功，生成 `App-Bwo0Jjh9.js`（116.53 kB）与 `App-DEON766N.css`。
2. `node scripts/package-win.mjs --reuse-backend`：首次在受限沙箱内失败，`app-builder.exe` 以 `spawn EPERM` 被拒绝；以完整权限重试同一命令成功。
3. 第一次安装失败：图形安装器在“正在安装”阶段反复提示“pivideo-harness 无法关闭”；静默安装有时退出码 0、有时 2，但目标目录始终没有任何文件。
4. 定位：`icacls` 检查项目目录里的 setup，末尾有 `Mandatory Label\Low Mandatory Level`；复制到桌面根目录或 `%LOCALAPPDATA%` 后，新文件没有低完整性标签。项目目录由沙箱写入，构建产物继承了低完整性。
5. 机制：低完整性进程不能写入正常完整性的 `%LOCALAPPDATA%\Programs`，也没有权限终止普通进程；安装器的进程检查因此反复失败，显示“无法关闭”，静默模式则直接退出。安装器封装层同时停用了默认的“按安装目录路径前缀查找进程”检查（`installer-overrides.nsh`），避免在特殊目录把安装器自身误判为应用。
6. 校验：可用安装包 162,663,410 字节，`Get-FileHash` 得到 `c479a16eb74cda8479c19a5dbece05150b022b27857813fc7da2648ca541da59`，与 `.sha256` 一致；`@electron/asar` 列出 24 个包内路径，含完整工作台入口和全部主进程模块；`resources/backend` 含后端 exe、yt-dlp 与 `_internal`。
7. 安装：从桌面根目录的正常完整性副本静默安装到 `%LOCALAPPDATA%\Programs\pivideo-harness`，退出码 0，`pivideo-harness.exe` 存在，卸载注册项和开始菜单快捷方式均已创建。
8. 启动验证：Playwright 连接已安装 exe，窗口标题 `pivideo-harness`，URL 为 `…/Programs/pivideo-harness/resources/app.asar/dist/desktop.html`；页面出现“运行设置”“登录 / 注册”“DECODE YOUR VEDIO”、四种分析模式和“开始分析”，无页面错误。截图 `.local/learning/DESKTOP-FULL/final-installed/installed-app.png`。
9. 卸载验证：此前隔离安装用 `verify-install.ps1 -UninstallState …` 卸载退出码 0，程序与注册项移除、profile 保留；本轮产生的多个测试安装已逐个卸载并清理。
10. 测试限制：`node --test` 直接运行时 17 个文件均 `spawn EPERM`；`--test-isolation=none` 后 71 项中 53 通过、18 失败。18 项均可追溯到沙箱禁止管道子进程（11 项直接 EPERM，7 项 runtime-manager 因注入的 fake 子进程无法启动），未发现业务断言回归，但不能宣称测试全部通过。

### 低完整性标签排查（本次关键）

- 现象：同一安装包，从项目目录运行失败，复制到桌面后成功；失败时既不报安装错误，也不写文件。
- 关键证据：`icacls <setup>` 是否出现 `Mandatory Label\Low Mandatory Level`。项目目录、沙箱临时目录中的文件可能出现；桌面根目录、`%LOCALAPPDATA%` 的副本没有。
- 恢复：把 setup 复制到普通用户目录后再运行；不要通过改系统权限或关闭安全机制绕过。复制后重新核对 SHA-256，避免复制到损坏文件。
- 边界：这是当前沙箱工作区的文件完整性现象，不是安装器业务代码缺陷；普通用户从浏览器下载或从 U 盘复制的安装包一般不会带这个标签。

初始失败与修正：打包器在沙箱内无法启动 `app-builder.exe`，不是配置错误；以完整权限重试，未改脚本。此前 `npm.ps1` 同样因命名管道被拒绝，改用 `node` 直接执行脚本。安装器的“无法关闭”最终定位为低完整性标签，而不是应用没退出；把安装包复制到普通目录后安装成功。

## 运行前置与“系统就绪”的真实含义

安装包只带 Electron、桌面工作台和内置 FastAPI/yt-dlp，**不带** MySQL、Redis、MinIO、RocketMQ、Qdrant、Pi Agent、FFmpeg、Tesseract 和模型服务。桌面能打开、能登录，不等于能上传或分析。

- `系统就绪` 只是界面状态（没有上传/没有后台任务/浏览器在线），**不查询后台依赖**；不要把它当成分析链路可用。
- 上传依赖 MinIO（9000）；提交分析依赖 RocketMQ（9876/10911）、Qdrant（6333）和 Pi Agent（3100）；模型、ASR、FFmpeg、Tesseract 还需各自配置。
- 启动本机依赖：

```powershell
cd C:\path\to\pivideo-harness
docker compose --env-file .env up -d
cd pi-agent
npm start
```

- 后台 API 已在 8000 运行时，桌面会把它识别为“外部服务”；桌面自己的“启动应用后台”需要先在“运行设置”里选择 `.env`，否则内置后端缺少数据库/模型配置。两者不要同时占用 8000。
- 检查方式：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/ready
$env:PIVIDEO_ENV_FILE = 'C:\path\to\pivideo-harness\.env'
& 'C:\path\to\pivideo-harness\server-python\.venv\Scripts\python.exe' `
  'C:\path\to\pivideo-harness\server-python\desktop_entry.py' doctor --json
```

本次排查启动 MinIO、Qdrant、RocketMQ NameServer/Broker 和 Pi Agent 后，`doctor --json` 的 mysql、redis、minio、qdrant、rocketmq、ffmpeg、tesseract、model_config、pi 九项全部 pass。随后还需要用户先注册/登录账号，再导入视频并提交分析；没有账号时上传按钮会提示登录。

## 实验 A：用户亲手跑通

前置：Windows x64；关闭正在运行的旧版 `pivideo-harness`。步骤：

```powershell
$setup = 'C:\path\to\downloads\pivideo-harness-0.1.0-windows-x64-setup.exe'
(Get-FileHash $setup -Algorithm SHA256).Hash
icacls $setup   # 确认没有 "Mandatory Label\Low Mandatory Level"
Start-Process $setup
```

预期：哈希为 `c479a16eb74cda8479c19a5dbece05150b022b27857813fc7da2648ca541da59`；安装向导可选目录；完成后开始菜单出现 `pivideo-harness`；打开后看到完整工作台而不是旧版简版页面。**不要运行 `desktop/release/` 里的副本**，那里是低完整性文件；若只能拿到项目内副本，先复制到桌面或用户目录再运行。无需启动 Docker 即可看到窗口，但登录/分析需要外部依赖。

## 实验 B：制造失败并恢复

只操作隔离对象：把“运行设置”中的本机后台地址改成一个未被占用的回环端口（例如 `http://127.0.0.1:8123`），或在启动前用另一个进程占用 8000。观察：运行设置显示未连接/端口占用，点击“启动应用后台”失败并给出诊断。定位：先用 `netstat -ano | findstr :8000` 确认占用，再点“检查依赖”看 MySQL/Redis 等项。恢复：关闭占用进程或改回可用端口，重新“启动应用后台”，确认状态为“已连接 · 运行中”。不要停止共享业务容器。

## 实验 C：独立排查或改进

现象：安装后双击无窗口，或窗口打开但一直提示后台不可用。约束：不得关闭系统沙箱、不得改共享数据库。请独立选择证据（安装目录是否存在 `resources/backend/pivideo-harness-backend.exe`、`%APPDATA%\pivideo-harness` 日志、任务管理器进程、`doctor` 输出），判断问题在“安装/启动”“端口”“外部依赖”还是“模型配置”哪一层，并写出恢复步骤和验证方式。纸面推演不算运行实验。

## 自测与回执

1. 为什么安装包不能直接使用 `desktop/node_modules/electron/electron.exe`？
2. `resources/app.asar` 与 `resources/backend` 分别负责什么？卸载后哪些数据会保留？
3. 安装成功但“检查依赖”失败，说明哪一层没就绪？先看哪两个证据？
4. 未签名安装包被 SmartScreen 拦截时，正确处置和不应做的操作分别是什么？
5. 同一个 setup 从项目目录运行失败、复制到桌面后成功，先用哪个命令判断完整性标签？为什么不能靠关闭杀毒或改系统权限解决？

回执模板见 [学习 README](README.md#用户完成回执)。没有用户回执前，本卡保持 awaiting_user_lab。

## 排错、清理和参考

- 安装失败：先运行 `icacls <setup>`，若出现 `Mandatory Label\Low Mandatory Level`，把 setup 复制到桌面或 `%LOCALAPPDATA%` 后再运行；复制后重新核对 SHA-256。不要直接从 `desktop/release/` 运行，也不要靠关闭安全机制绕过。
- 启动失败：检查安装目录 `resources\backend\pivideo-harness-backend.exe` 是否存在，手动运行 `…\pivideo-harness-backend.exe doctor --json`。
- 卸载验证会保留 `%APPDATA%\pivideo-harness` 等用户配置；需要彻底清理时由用户自行确认后删除。
- 原始资料：electron-builder NSIS 配置文档、Electron `contextIsolation`/asar 文档、PyInstaller spec 文档、Microsoft 完整性级别（Mandatory Integrity Control）文档；项目内 [打包说明](../../desktop/packaging/README.md)、[完整实施清单](../technical/desktop-complete-implementation.md)、[进度记录](../technical/07-progress.md)。
- 当前状态：应用已安装在 `%LOCALAPPDATA%\Programs\pivideo-harness`，开始菜单可启动；可用安装包在桌面根目录和 `%LOCALAPPDATA%\pivideo-harness-setup\`。
- 下一项候选：DES-06 整项验收（需 UX-01、QA-05 与真实视频任务）或用户指定的下一个功能切片；不自动开始。
