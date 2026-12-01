# DES-01 最小桌面窗口实施计划

日期：2026-11-20。用户在参考架构说明后要求“继续”，沿用已提出的 Electron + Vue + 后续应用托管本地后台方向。当前只实施 DES-01，不把 Node utilityProcess 直接用于 Python，也不迁移数据库。

## 前置与验收

GOV-01 本项需要的工程前置为可追溯源码职责和失败影响基线：已核对 13 处链路锚点、Python 语法、正常只读定位、故意缺失文件与改正路径；证据 `.local/learning/GOV-01/desktop-prerequisite-baseline.json`。该基线不证明业务运行通过，不替代 GOV-01 待补的用户实操。工程验证和 learned 分开记录。

单一交付：Electron 本地窗口，Vue 最小入口与两个导航页，使用隔离用户目录运行测试；不连接服务、不运行模型、不提供文件/凭据/任意 IPC。开发运行前构建本地资源，初版不设置热更新服务器。

## 文件职责

- `desktop/package.json` / 锁文件：精确锁定 Electron 与测试驱动，提供 dev/build/test。
- `desktop/main.cjs`：窗口生命周期、固定本地入口、禁止外部窗口/导航和页面权限。
- `desktop/vite.config.mjs`：复用 client 中 Vue/Vite 依赖和源码目录，构建到 desktop/dist，使用相对资源地址。
- `desktop/scripts/build.mjs`：从任意当前目录定位现有 Vite 并构建；返回失败退出码。
- `client/desktop.html` / `client/src/desktop-main.js` / `client/src/DesktopApp.vue`：桌面专用最小 Vue 页面，复用现有全局样式；Web 原入口保持兼容。
- `desktop/tests/window.test.mjs`：真实 Electron 窗口验证，不以模拟 BrowserWindow 代替运行验证。

## 执行步骤

- [x] 编写真实窗口验收：启动、两页导航、隔离设置、外部窗口拒绝、关闭退出；缺失构建资源应非零退出。
- [x] 运行首次失败，保留原始记录。未有实现时不能判通过。
- [x] 实现固定本地窗口和 Vue 入口，安装锁定开发依赖，构建。
- [x] 运行真实窗口验收、已有 Web 测试与构建。Web 29 项和两类构建通过；窗口两项失败，原始日志保留。
- [x] 更新学习卡、需求映射和进度，分别记录实际结果与用户待实验。没有 Git 元数据，不创建或虚构提交。
- [x] 解决正常 GUI 启动 0x80000003 并完成真实窗口验收；用户普通终端安装已校验组件后确认窗口出现，最终 8 项全过，未关闭沙箱。

实施内修正：旧诊断指定名称引入管理员要求，已改为无名+DACL 内存复制；增加 scripts/runtime.mjs、install-runtime.mjs 解决低完整性映像启动问题。当前仅开发运行组件安装，不是 DES-06 产品安装包。自动测试修正尾部路径引号、被阻止导航等待、关闭后引用和 DPI 尺寸取整；证据见学习卡，初始失败不删除。

## 边界

测试只用 `.local/learning/DES-01/` 中独立 profile，测试结束只关闭测试自身应用；不杀其他 Electron 进程。当前 `electron.exe` 由开发依赖提供，不是 pivideo-harness 安装交付产物；NSIS、后台连接、preload 健康检查和服务托管仍按后续原依赖验收。

依据：[范围设计](../learning/DES-01-electron-scope.md)、[Electron 安全建议](https://www.electronjs.org/docs/latest/tutorial/security)、[BrowserWindow](https://www.electronjs.org/docs/latest/api/browser-window)。2026-11-20 查 npm，Electron 为 45.4.1，所需 Node >=22.12.0；本机 Node 24.19.0。仅锁定本次实际版本，不复制参考项目版本。
