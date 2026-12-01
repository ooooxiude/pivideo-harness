# DES-02：固定健康检查与桌面权限边界

## 任务卡

- 日期：2026-11-23；关联 M02 / DES-02、参考 ENV-01、L05 主题。课程编号只作关联，不表示此前课程已经完成或已进入排期 D5。
- 前置：DES-01 工程已验收，用户已反馈窗口出现；DES-01 学习仍 practicing。
- 场景：用户点击“检查桌面连接”，确认页面可以通过指定入口请求主进程；不会误认为视频后台已经就绪。
- 本次交付：固定 preload 方法、严格请求和返回 DTO、来源窗口/main frame 校验、1500ms 截止时间、按钮状态及真实正常/异常/恢复测试。
- 工程状态：engineering_verified；学习状态：awaiting_user_lab。尚无本项用户实操回执，不标 learned。
- 范围：不连接 FastAPI，不启动 Python/Pi 或中间件，不增加登录/选文件/通用网络方法，不激活 DES-03。
- 实验模式：本机真实 Electron + 测试进程内处理函数替身；零模型请求、零业务数据读写。个人证据 `.local/learning/DES-02/`。
- 设计与步骤：[实施计划](../technical/DES-02-bridge-plan.md)。

## 场景、落地方案与取舍

本次验证的工程行为是“页面只能调用指定操作，并能识别错误、超时和恢复”。

1. **渲染页面**负责按钮和状态，继续没有 Node 的 require/process，不能执行系统命令。
2. **preload**像一个只提供指定服务的柜台。这里只给页面一个 healthCheck，不能由页面指定频道、网址、文件路径或 SQL。
3. **IPC 与来源校验**把请求交给主进程。主进程既检查请求内容，也核对是否来自登记窗口的主 frame 和固定本地页面。
4. **DTO**是一份有固定字段的回执。成功、无效请求、来源被拒绝、超时、通信不可用和坏响应可以区分，不把内部异常或未知字段直接交给页面。
5. **截止时间**避免按钮一直等待。1500ms 未收到结果便提示重试；停止等待不等于取消后台工作。当前检查不执行长任务，后续任务取消仍需 HAR 的独立设计。

采用 Electron 官方的 contextBridge 与 invoke/handle 模式。若直接在页面请求任意 HTTP，会跳过本项权限边界；若暴露通用 invoke，页面就能自己挑选频道。因此使用一个固定方法，页面的 connect-src none 和 Electron sandbox/contextIsolation 保留。

“桌面连接正常”仅证明这条本地桥接链路正常。FastAPI 在线、数据库就绪、模型可用、视频任务成功是其他层次，不能据此宣称通过。

## 模块、数据流与定位入口

```text
DesktopApp.vue 的检查按钮
  → window.pivideo.healthCheck({protocolVersion:1})
  → desktop/preload.cjs（参数检查、固定频道、超时、回执校验）
  → desktop:health:v1
  → main.cjs 注册的 health-bridge.cjs::createHealthHandler
  → 校验来源与请求 → 固定 DTO → 页面显示状态
```

真实文件：

- `desktop/main.cjs`：设置绝对 preload 路径，为本窗口注册 handler，窗口关闭时清理。
- `desktop/preload.cjs`：沙箱内自包含，只 require Electron，主 frame 才公开 API；没有通用 ipcRenderer/命令/网络代理。
- `desktop/health-bridge.cjs`：检查 sender、主 frame 身份、固定本地 URL、唯一 protocolVersion=1 字段；不访问网络或磁盘。
- `client/src/DesktopApp.vue`：按钮等待/成功/失败显示，等待时防重复点击。
- `desktop/tests/health-bridge.test.cjs`：主进程来源和请求边界单元检查。
- `desktop/tests/bridge.test.mjs`：真实窗口中的按钮、隔离 API、另一窗口拒绝、未登记频道拒绝、超时/坏响应/异常和恢复。

正常请求：

```json
{"protocolVersion":1}
```

成功回执：

```json
{"ok":true,"data":{"service":"desktop-main","status":"ready","protocolVersion":1},"error":null}
```

超时回执示例（本机测试已实际观察）：

```json
{"ok":false,"data":null,"error":{"code":"BRIDGE_TIMEOUT","message":"检查超时，请重试"}}
```

错误 code 为 INVALID_REQUEST / SENDER_DENIED / BRIDGE_TIMEOUT / BRIDGE_UNAVAILABLE / INVALID_RESPONSE。preload 重建允许的字段和固定错误说明，不回显替身里的未知字段或内部异常。业务数据没有保存位置；只有测试 DTO/截图写入隔离目录。

## 改动、取舍与 AI 验证

环境：Windows x64；Node 命令行 24.19.0；Electron 45.4.1 / 内嵌 Node 24.22.3。使用 DES-01 已校验的当前用户目录运行组件，未安装新依赖、未改变安全标签。

| 检查 | 已执行结果 |
| --- | --- |
| 首次主进程/真实窗口测试 | 2 项失败：handler 模块尚不存在，界面尚无检查按钮；保留 initial-red.log |
| 桌面构建 | 通过；本地页面、preload 和主进程实际启动 |
| 第一次实现后测试 | 单元通过，真实窗口测试因测试代码在 app.evaluate 中使用不可用 require 失败；改为在测试端计算路径并作为参数传入，未降低产品隔离 |
| 正常按钮与 DTO | 实际显示“桌面连接正常”，仅一个公开 healthCheck 方法，渲染页无 require/process/invoke/runCommand |
| 非法请求 | 缺参数、null、错误版本、额外 URL 字段、多余参数全部 INVALID_REQUEST |
| 来源边界 | 单元覆盖不同 sender、非主 frame、带 query 的页面和已销毁窗口；真实另一窗口同页面请求 SENDER_DENIED |
| 未登记方法/频道 | 页面没有通用调用方法；测试专用隐藏窗口尝试未登记频道，被 Electron 拒绝，无产品调试接口 |
| 超时与恢复 | 仅替换测试应用自己的 handler 为不返回的替身，实际返回 BRIDGE_TIMEOUT，界面提示超时、按钮恢复；恢复正常 handler 后再次检查成功 |
| 坏响应与内部异常 | 替身的 fake-private 字段/异常不会出现在页面 DTO；分别归一为 INVALID_RESPONSE / BRIDGE_UNAVAILABLE |
| 桌面完整回归 | `npm --prefix desktop test`：10 项通过，0 失败，0 跳过，含既有窗口/退出/资源缺失和本项桥接 |
| Web 原入口构建 | `npm --prefix client run build` 通过，Web 入口与业务请求未改 |

证据：`.local/learning/DES-02/initial-red.log`、bridge-first-run.log、bridge-second-run.log、desktop-tests.log、bridge-result.json、bridge.png、timeout.png。成功截图已查看；初始失败未被覆盖。

交付材料检查初次使用 Python 默认 GBK 编码读取中文 UTF-8 DTO 时失败，改为显式 UTF-8 后重跑通过；这是检查脚本的编码修正，不是业务或桥接故障。最终结果另记 delivery-status.json。

边界：没有 FastAPI/模型/数据库连通实验，不把本项计为 DES-03、CFG、HAR 或 QA-05 专项验收。子 frame 的拒绝有单元证据；另一窗口的拒绝有真实 Electron 证据，不冒称全部跨域安全场景已测。

## 实验 A：用户亲手跑通

在项目根目录的普通终端执行：

```powershell
npm --prefix desktop run dev
```

命令先构建页面再启动桌面应用，不连接视频后台。若旧窗口仍开着，新窗口显示的是本次构建，避免在旧窗口寻找新按钮。

在工作台点击“检查桌面连接”。**用户预期，尚待你的回执**：从“尚未检查桌面连接”变为“桌面连接正常”；按钮可再次点击，下方仍说明视频服务尚未接入。切换使用指南再返回，观察状态；关闭这个窗口即可退出本次手动实验，不必停止共享服务。

## 实验 B：制造失败并恢复

不修改正常应用、不停止数据库。从项目根目录运行：

```powershell
npm --prefix desktop run build
node --test desktop/tests/bridge.test.mjs
```

第二条使用自己的 `.local/learning/DES-02/profile-<时间>/` 创建真实测试应用。它只替换该测试应用的健康检查处理函数：正常 → 一直无响应 → 坏响应 → 内部异常 → 恢复正常。测试专用隐藏窗口和探测 preload 也只在实验目录，未向产品增加任意调用接口。

**预期**：此单文件测试显示 1 项通过、0 失败；timeout.png 显示“检查超时，请重试”，bridge.png 显示恢复正常，bridge-result.json 有稳定错误 code 和 recovery=passed。AI 已执行成功，你的输出仍需自己记录；只有终端结果为通过才能填通过。

恢复是重新登记该测试应用的正常 handler 后再次点击检查，不是重新运行模型；测试退出时关闭自己的应用。若测试中断，记录本次 profile/进程，不要批量结束所有 Electron 或关闭你的正常窗口。

## 实验 C：独立排查或改进

现象：“桌面连接正常”，但导入按钮仍禁用。请选择应检查的下一层证据，说明为什么本项回执不足以证明视频功能可用，以及你会如何确认恢复。只使用本项界面说明和当前任务记录，不启动真实分析或改数据库；这是定位判断练习，不冒充后台运行实验。

## 自测与回执

1. 为什么页面需要一个固定 healthCheck，而不能拿到通用 invoke？
2. 1500ms 超时证明了什么，不能证明什么？
3. 检查成功后，接入真实视频服务仍缺哪一层验证？

按 [回执模板](README.md#用户完成回执) 记录正常、异常/恢复和独立排查的观察。当前 awaiting_user_lab；DES-01/GOV-01 的学习状态不因本项 AI 验收改变。

## 排错、清理和参考

- 没有按钮：检查是否为旧窗口，关闭本次旧窗口并用 dev 重建；start 只加载已有构建。
- 连接暂不可用：先看独立启动日志中的 MAIN_STARTED/APP_READY，以及 preload 是否正确加载，不要据此重装数据库。
- 超时：看本项 DTO 和测试记录，先区分测试替身与正常程序。截止时间只是停止等待，未来真实后台的取消由其他任务实现。
- 清理仅针对自己生成的 DES-02 profile/截图/探测文件；本次为保留证据未删除，不清空 `.local` 或业务数据。
- 源码参考：`desktop/preload.cjs`、`desktop/health-bridge.cjs`、`desktop/main.cjs`、`client/src/DesktopApp.vue`。
- 原始文档（2026-11-23 核对）：[Electron IPC](https://www.electronjs.org/docs/latest/tutorial/ipc)、[contextBridge](https://www.electronjs.org/docs/latest/api/context-bridge)。固定单方法与隔离设计沿用现有产品蓝图，不照搬参考项目审计业务。

下一项候选是补齐 GOV-02 环境诊断，再按前置进入 DES-03 连接真实 API；均未自动开始。本项答疑、实验修正仍留在 DES-02。
