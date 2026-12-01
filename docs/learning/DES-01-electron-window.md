# DES-01：第一个 Electron 桌面窗口

**当前有效状态（2026-11-23）：最小窗口工程验收通过，8 项测试全部通过；用户已确认窗口出现，学习仍 practicing。** 下文保留初始失败历史。旧版带名称的窗口站探测会因普通用户无命名权限误报，不能用其错误 5 证明用户环境受限；当前诊断 v2 已修正并通过。实际恢复使用普通终端安装已校验的官方开发运行组件，不修改安全标签或关闭沙箱。

## 任务卡

- 日期：2026-11-20；关联 M02 / DES-01、参考 ENV-01 的窗口部分。
- 用户要求参考 pi-audit-harness 后“继续”。采用打开应用后逐步由桌面管理本地后台的方向；本次仅最小窗口，不迁移框架或数据库。
- 前置：GOV-01 源码职责基线已由 AI 补齐静态核验；学习仍 practicing，缺少的用户正常/异常/独立终端回执没有被替代。
- 输入：现有 Vue/Vite 工程；输出：`desktop/` 启动入口、独立 Vue 页面、构建产物和真实窗口测试。
- 工程状态：engineering_verified，仅限 DES-01 最小窗口、导航、缩放和退出，不代表后续视频闭环或安装交付。
- 学习状态：practicing；已收到用户启动截图与“没有出现窗口”的回执，正常路径尚未通过，不标 learned。
- 成功条件：Windows x64 中窗口打开、两个入口切换、缩放与关闭正常；至少一条异常路径可解释并恢复。
- 失败条件：正常设置下窗口不能打开，或本地资源缺失却无明确失败。初期启动故障现已恢复；缺失资源已验证退出码 1 和明确错误。
- 费用与数据：无模型/视频/数据库调用；依赖下载不发送业务材料，实验写入 `.local/learning/DES-01/`。

## 先理解并预测

这次实验要观察：Vue 如何从浏览器页面进入桌面窗口，以及“构建成功”和“实际打开成功”的区别。

1. **主进程**：`desktop/main.cjs` 负责创建窗口和退出。以后在这里管理受控后台服务。
2. **渲染页面**：`DesktopApp.vue` 负责界面，`activePage` 切换工作台/使用指南。
3. **构建**：Vite 把 Vue 源文件转换为本地 HTML、JS、CSS；Electron 加载 `desktop/dist/desktop.html`。
4. **隔离**：页面没有 Node 权限，也没有 IPC。以后用 DES-02 的固定 preload 方法逐步增加能力。

预测：修改 `DesktopApp.vue` 后，直接运行 `npm start` 会显示旧内容还是新内容？本阶段 `start` 只加载旧产物，`dev` 才先重建，因此修改后应重新运行 `dev`。

按需定位实现时，可查看以下入口；不要求逐行学习语法：

```javascript
import { createApp } from 'vue'
import './style.css'
import DesktopApp from './DesktopApp.vue'

createApp(DesktopApp).mount('#app')
```

## 代码与数据流

```text
npm --prefix desktop run dev
  → scripts/build.mjs → 现有 client Vite/Vue + desktop/vite.config.mjs
  → desktop/dist/desktop.html 与相对路径 assets
  → Electron main.cjs → BrowserWindow.loadFile
  → desktop-main.js → DesktopApp.vue
```

主进程不加载现有 App.vue，避免尚未接入安全桥接时触发现有登录、上传或业务请求。复用现有 Vue、Vite 和 `style.css`；Web 的 `main.js`、App.vue、API 与代理配置未改。当前无后端调用链、无凭据保存、无业务数据写入。

异常路径：构建资源缺失 → `DESKTOP_ASSETS_MISSING` → 非零退出；若 Electron 在加载项目代码之前就退出，则可能看不到该应用错误，须先定位运行组件。当前真实测试发生在更早阶段，资源缺失场景也未通过。

## 改动、取舍与 AI 验证（初期历史）

采用本地打包页面，不使用任意远程 URL；禁用页面网络、弹窗、导航、下载和权限请求。开发阶段使用固定本地文件入口；自定义协议和后续业务请求在实际接入时另行设计。未新增通用命令、文件或 IPC 接口。普通关闭退出本应用，不接触后台服务或其他 Electron 实例。

环境：Windows 11 家庭版中文版 build 26200 / x64；Node 24.19.0，npm 11.17.0；Electron 45.4.1、playwright-core 1.65.1 均精确锁定。版本查自 npm，未直接复制参考项目的版本。

| 已执行检查 | 实际结果 |
| --- | --- |
| 首次 `node --test desktop/tests/window.test.mjs` | 2 项失败，原因是桌面入口尚不存在；保留 initial-red.log |
| desktop `npm install --no-fund` | 安装成功，当时 npm audit 为 0 告警；不代表全产品依赖审计完成 |
| desktop `npm run build` | 通过；最初配置打包产生可选 esbuild 未解析警告，改用 Vite 原生配置加载后再次通过且该警告消失 |
| client `npm test` | 29 项通过，0 失败；预期的权限错误测试输出不等于测试失败 |
| client `npm run build` | 通过；Web 原入口继续可构建 |
| Electron 运行组件下载 | 默认下载无进展，取消；官方地址 curl 过慢，取消；镜像下载成功，与 npm 官方包 checksums.json 的 SHA256 匹配后解压至本次依赖目录 |
| desktop `npm test` | 2 项失败，启动进程退出 2147483651（0x80000003），未出现可验收窗口 |
| 运行组件隔离诊断 | 同一 exe 在 Node 模式输出 45.4.1；正常 GUI `--version` 退出 0x80000003；关闭 GPU、关闭原生遮挡计算均无效；仅关闭沙箱的版本查询成功 |
| 桌面人工检查 | 获取了桌面与窗口清单；启动对话框短暂出现后消失，没有确认产品窗口，不算人工通过 |

诊断未修改生产启动参数、系统驱动、系统权限或全局代理。关闭沙箱仅用于无业务数据的版本查询定位，不用于正式运行或验收。上游有相似 Windows/虚拟显示设备问题记录，本机也存在虚拟显示适配器，但没有足够证据确认根因，不把相似案例当定论。

证据在 `.local/learning/DES-01/`：`initial-red.log`、`window-test-first.log`（下载阶段取消）、`window-test.log`、`window-launch-debug.log`、`runtime-checksum.json`、`web-build.log`。没有 `window.png` 成功截图或成功 window-result.json，不伪造。安装、卸载、模型功能和用户实操均未验收。

## 实验 A：用户亲手跑通

在自己的 PowerShell 打开项目目录，运行：

```powershell
Set-Location -LiteralPath 'C:\path\to\pivideo-harness'
npm --prefix desktop run dev
```

第一行定位工作区，第二行构建界面并启动桌面程序；不启动业务后台、不调用模型。依赖若不存在，先按 [桌面 README](../../desktop/README.md) 安装。

当前 AI 已验证窗口标题 pivideo-harness、两页切换、尺寸调整、关闭退出；用户已反馈窗口出现。你的练习目标：点使用指南再返回工作台，拖动并缩放窗口，通过右上角关闭后再运行 start；记录自己的观察。导入按钮禁用，页面明确写着尚未接入视频业务。

请先记录能否出现窗口。若也立即退出，保留真实终端输出；不要为了看到界面添加关闭沙箱参数，不需要停止任何现有服务。用户独立终端结果有助于区分执行环境与普通交互会话，本次没有假定二者相同。

## 实验 B：制造失败并恢复

只对测试创建的目录操作，不改现有 `dist`、数据库或用户配置。从项目根目录运行：

```powershell
npm --prefix desktop run build
npm --prefix desktop test
```

第二个测试自动把主进程文件复制到 `.local/learning/DES-01/missing-assets-<时间>/`，那里没有 dist，预期错误 `DESKTOP_ASSETS_MISSING` 和退出码 1。测试不会移动或删除原构建资源。第一个测试会尝试真实窗口、切页、检查隔离设置和关闭退出。

**初始限制已恢复**：早期 Electron 更早退出，未能验证资源缺失错误；改用普通用户安装的已校验组件后，同一测试已实际验证 DESKTOP_ASSETS_MISSING 和退出码 1。初始失败仍保留。

## 实验 C：独立完成一处改动

独立排查“构建成功却没有窗口”：选择查看构建日志、启动器的 result.json 或主进程阶段记录，说明哪项能区分“没有进入主进程”和“进入主进程但页面没加载”。约束是不改系统权限、不停止共享服务、不重装数据库。验收是用实际记录说明故障层和下一步证据，不要求写代码。

## 自测与回执

1. 谁创建窗口，谁显示工作台内容？
2. 为什么 Web/桌面构建通过还不能证明 `.exe` 可交付？
3. 未来增加原生选文件，应把权限放在哪里，为什么？

按 [回执模板](README.md#用户完成回执) 提交正常、异常、恢复和独立排查的观察；当前 practicing，仍缺恢复与独立验证。

## 2026-11-23：无窗口的定位与启动观测改进

用户回执：已在自己的命令行运行 `npm --prefix desktop run dev`，截图显示构建成功，并明确回答“没有出现窗口”。这是实际失败观察，不能记成正常路径通过，也不能继续要求用户重复同一个无诊断启动命令。

本次改动：dev/start 改为先进入 `scripts/launch.mjs`；开发启动器保存退出码、有限大小的进程输出和起止时间，遇到提前原生崩溃时返回 npm 失败并提示记录位置。main.cjs 增加四个生命周期标记及渲染进程退出原因，帮助区分窗口未创建、页面未加载和渲染退出。没有新增业务网络或系统权限。运行 `npm --prefix desktop start` 可直接复现退出 `0x80000003`，主进程标记未出现。

进一步原生调试（仅本项自己的 `electron.exe --version` 子进程，无视频/凭据）：固定崩溃位于模块偏移 `0x34621ba`。检查邻近只读指令并与 Chromium 源码对应，可识别为 `CreateAlternateDesktop(Desktop::kAlternateWinstation)` 的返回值检查；在断点读取到返回值 EAX=12。Chromium 枚举定义 12 为 `SBOX_ERROR_CANNOT_CREATE_WINSTATION`。因此当前更具体的失败点是“预创建隔离窗口站失败”；此前虚拟显卡假设没有被证明。没有修改 Electron 二进制或跳过失败检查。

在当前执行会话独立调用 Windows CreateWindowStationW 创建随机命名的测试对象，返回错误 5（Access is denied），未创建成功。PowerShell 诊断再次得到错误 5，完整性 SID 为 S-1-16-8192。不能由完整性级别单独判断权限，也不能据此证明用户普通终端一定相同。此次只定位到拒绝位置，尚未查明权限/会话条件的最终来源。

补充诊断入口（项目根目录，CMD/PowerShell 均可）：

```powershell
npm --prefix desktop run diagnose
```

观察点：窗口站创建成功/失败、错误码、完整性 SID，以及输出的记录位置。诊断用内置 Windows PowerShell 执行固定本地探测；不更改执行策略、不打印其他用户组或环境变量，不改驱动/注册表/权限，创建成功会关闭自己的句柄。无法执行时保留诊断错误，不降低系统保护。

正常探测的预期是“创建成功，已关闭测试对象”，异常探测可能显示“创建失败，错误码 5”；这项结果本身不代表窗口通过。恢复方案取决于普通终端的实际输出，当前不执行重启、注销、禁用远程显示或修改安全策略。

本次已执行：启动器正常退出、原生异常退出、缺失可执行文件的 3 项测试从缺失模块初始失败到全部通过；增加真实 Windows 探测输出与句柄关闭约束测试，合计 4 项通过。Electron 真实窗口原有两项仍未通过，诊断器正确记录失败不等于桌面功能成功。

新增证据：`.local/learning/DES-01/launch-red.log`、`launch-green.log`、`diagnostic-tests.log`、startup-* 目录、native-debug-events.json、native-failure-code.json、crash-disassembly.txt、window-station-probe.json、diagnostic-* 目录。反汇编辅助库 capstone 5.0.6 仅装入该实验目录，不属于产品依赖；没有业务数据或凭据发送。

原始依据：[Chromium 初始化流程](https://chromium.googlesource.com/chromium/src/+/main/sandbox/policy/sandbox.cc)、[窗口站错误枚举](https://chromium.googlesource.com/chromium/src.git/+/refs/heads/master/sandbox/win/src/sandbox_types.h)、[Electron Windows 入口](https://github.com/electron/electron/blob/v45.4.1/shell/app/electron_main_win.cc)。源码对应属于结合实测指令/返回值的定位，不冒称已经加载完整上游调试符号。某次抓取上游源码超时、原生附加控制台/日志选项探测均未解决退出，也予保留。

## 排错、清理和参考

- 白屏：先看 `desktop/dist/desktop.html` 与 assets 是否存在，再看构建日志；当前界面构建使用相对资源路径。
- 一闪而过/无窗口：先记录终端退出情况，核对实际 exe 的完整性级别。当前 `npm --prefix desktop test` 已 8 项通过；旧版错误探测记录不能作为当前结论。
- 文件修改没生效：`npm start` 不重建，关闭应用后运行 `npm run dev`。
- 清理只涉及测试生成的 `.local/learning/DES-01/` profile/副本；不要清空整个 `.local` 或旧业务数据。当前为保留证据尚未清理。

原始资料（2026-11-20 核对）：[Electron BrowserWindow](https://www.electronjs.org/docs/latest/api/browser-window)、[安全建议](https://www.electronjs.org/docs/latest/tutorial/security)、[上游相似启动问题](https://github.com/electron/electron/issues/54552)。项目依据：[范围卡](DES-01-electron-scope.md)、[实施计划](../technical/DES-01-window-plan.md)。

下一项候选：DES-02 固定 preload 健康检查，尚未开始。当前只继续本项用户实操与答疑；没有 pivideo-harness 安装 `.exe` 产物，不能把开发依赖的 electron.exe 当作安装包。

## 2026-11-23：诊断纠正、恢复与最终验收

最初的诊断器使用随机窗口站名称。根据 [Microsoft CreateWindowStationW](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-createwindowstationw)，普通用户应传空名称，指定名称需要管理员权限。因此用户截图中的错误 5 是无效的普通用户探测，先前“用户普通终端也被同样限制”的结论已撤回；旧记录保留为诊断失败。修正 v2 为无名称、复制当前窗口站 DACL 到内存并使用 Chromium 的两种访问掩码，实际两个探测均成功。

真正差异在可执行文件：依赖目录 electron.exe 带继承的 Low 完整性标签。只运行版本/身份查询，普通 Node 的子进程完整性为 8192，而相同调用经该 Electron 映像变为 4096。这与 [Microsoft MIC 进程创建规则](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control) 一致：进程采用用户与映像完整性级别中的较低值。终端是中等完整性并不能保证它启动的低标签映像也是中等完整性。

恢复方式：用户在普通终端执行 `npm --prefix desktop run runtime:install`。安装器校验当前 zip 固定 SHA256 和其中 exe 的固定 SHA256，将组件按普通继承权限安装到 `%LOCALAPPDATA%/pivideo-harness/runtimes/electron-45.4.1-win32-x64/`；新组件 Node 身份探测为 8192 才登记启用。启动器/测试共享选择器并校验 exe，错误归档、错误组件或低完整性安装不能静默通过；不会改原有安全标签或覆盖未知目录。缓存 zip 缺失时明确失败，本入口不是通用在线安装器或产品安装包。

用户回执：运行安装和 start 后明确回答“窗口已出现”。AI 随后在独立 profile 执行真实 Electron 验收；没有关闭用户正在使用的正常应用。学习仍 practicing，尚无用户独立导航/异常恢复解释回执，不标 learned。

恢复后的测试又暴露四个验收脚本问题，均保留原始记录：

1. Windows 应用目录末尾反斜杠在自动启动参数中转义了引号，弹出“Unable to find Electron app”；这张用户截图来自 AI 测试，不是用户组件安装失败。现统一用 path.resolve 消除尾部分隔符。
2. 页面成功阻止外部导航后，Playwright 的定位器仍等待导航完成。改为观察实际 will-navigate 的 defaultPrevented 和主进程中的当前 URL，不用导航等待判断安全拦截。
3. Electron 退出后再访问 app.process() 的远程包装对象会报错；现在预先保存子进程引用，关闭后验证该进程退出码。
4. 高 DPI 下请求宽 980 得到 982。尺寸验收允许逻辑/物理像素及窗口边框产生的 4 像素取整差异，仍实际检查缩放后的尺寸和页面可见。

最终命令 `npm --prefix desktop test`：8 项通过、0 失败、0 跳过。覆盖正常窗口、两页切换、980×700 附近尺寸调整、sandbox=true/contextIsolation=true/nodeIntegration=false、渲染页无 require/process、弹窗/外部导航拒绝、关闭后退出码 0；独立缺失资源副本返回 DESKTOP_ASSETS_MISSING/退出码 1。另覆盖启动日志、异常退出、错误 exe/zip 校验和 Windows 诊断。当前 Electron 45.4.1 / 内嵌 Node 24.22.3 / x64。

实际证据：`.local/learning/DES-01/window-acceptance-dpi-verified.log`、`window-result.json`、`window.png`；失败分别在 window-after-runtime-install.log、window-after-path-fix.log、window-acceptance-final.log、window-acceptance-final-verified.log；诊断修正初始失败在 diagnostic-revision2-red.log。成功没有覆盖这些失败。用户目录的 pivideo-runtime.json 记录组件摘要、安装时间与完整性值。

本项仅工程验收通过，用户学习与 GOV-01 课程保持各自状态；无后端启动、模型调用、数据库迁移、NSIS 构建或 Git 提交。
