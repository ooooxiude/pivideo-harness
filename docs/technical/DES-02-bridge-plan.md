# DES-02 固定健康检查桥接实施计划

日期：2026-11-23。用户在 DES-01 验收后要求继续；沿用已确定的 Vue → 固定 preload → 主进程架构。本次只有 DES-02，不激活 DES-03 后台连接。

## 任务卡与范围

- 前置：DES-01 最小窗口已工程验收，用户确认打开；8 项既有测试通过。学习 practicing 独立保留。
- 关联：M02 / DES-02、参考 ENV-01；不增加课程或延长三周范围。
- 目标：一个固定健康检查方法和受校验 DTO；合法调用成功，额外字段、非法参数、多余参数、非本窗口/主 frame 来源拒绝。
- 输入：页面调用 `window.pivideo.healthCheck({protocolVersion: 1})`。
- 正常输出：`{ok:true,data:{service:'desktop-main',status:'ready',protocolVersion:1},error:null}`。
- 失败输出：`{ok:false,data:null,error:{code,message}}`；稳定 code 为 INVALID_REQUEST、SENDER_DENIED、BRIDGE_TIMEOUT、BRIDGE_UNAVAILABLE、INVALID_RESPONSE。无原始异常/路径/凭据。
- 超时：preload 固定 1500ms；页面不能选择 URL、路径、channel、执行命令或改变超时时间。
- 真实性：这是本机主进程桥接检查，不检查 FastAPI/模型/数据库，不声明视频服务就绪。
- 学习文档：`docs/learning/DES-02-fixed-health-bridge.md`；个人证据 `.local/learning/DES-02/`。

## 方案取舍

采用 Electron 官方的 contextBridge + ipcRenderer.invoke/ipcMain.handle，请求/响应 DTO 控制边界。页面直接请求本机 HTTP 会跳过本项固定桥接；暴露通用 invoke 或通用 request 会扩大权限，均不采用。既有 contextIsolation/sandbox/nodeIntegration=false 与页面 connect-src none 保留。

## 文件和职责

- `desktop/preload.cjs`：只向主 frame 暴露 healthCheck；检查参数个数，固定 channel，1500ms 截止时间，校验返回 DTO 并归一化错误。沙箱 preload 自包含，不依赖不被支持的任意本地 require。
- `desktop/health-bridge.cjs`：主进程来源校验、严格请求校验和固定 DTO；不访问网络/磁盘/密钥。
- `desktop/main.cjs`：设置固定 preload，窗口创建后注册本窗口 handler，窗口关闭清理。
- `client/src/DesktopApp.vue`：检查按钮和进行中/成功/失败状态；标明只验证桌面连接，视频服务未接入。
- `desktop/tests/health-bridge.test.cjs`：来源与参数边界单元测试。
- `desktop/tests/bridge.test.mjs`：独立 profile 真实 Electron，验证按钮、唯一公开方法、非法请求、另一窗口、超时、错误 DTO、异常回执和恢复。
- `desktop/tests/window.test.mjs`：保留 DES-01 回归和缺资源异常，不影响用户正常窗口。

## 执行与验收

- [x] 先写合法/非法与真实窗口验收，执行首次失败并保留日志。
- [x] 实现固定桥接与最小界面状态，保留渲染隔离，不引入依赖。
- [x] 构建桌面界面；桌面 10 项全过。超时、坏响应和 IPC 异常只替换测试应用自己的 handler，恢复后检查通过。
- [x] Web 原入口构建通过，文档链接和锁定元数据在交付检查中核对；不同层验收分别记录。
- [x] 更新学习卡、进度和需求映射；学习 awaiting_user_lab，DES-03 未开始。

官方核对（Electron 45.4.1 / 2026-11-23）：[IPC](https://www.electronjs.org/docs/latest/tutorial/ipc)、[contextBridge](https://www.electronjs.org/docs/latest/api/context-bridge)。当前无 Git 元数据，不创建或虚构提交。
