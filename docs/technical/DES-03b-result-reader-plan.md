# DES-03.b：已有分析状态与结果读取

日期：2026-11-23。用户在后台连接交付后要求继续；沿既定桌面受控桥接方案，选择一个只读功能闭环。前置 DES-03.a 工程验收满足；本次不代表 UX-01、AGT-03、SRC-06 全项完成。

## 方案与范围

在视频列表增加“查看已有分析”。独立结果面板允许填写原分析目标、选择 GENERAL/LEARNING/REVIEW/CREATION，点击查询后通过固定 analysisStatus 方法调用现有 GET /analysis/analysis-status。默认目标采用原 Web 工作台默认值；提示必须与原任务一致，自动路由后的任务需选最终模式。仅显示状态、原有警告和正文；不提交任务、不调用模型、不开放任意地址。

比较：直接加载整个 Web 会扩大桌面页面权限及功能范围；新增媒体摘要接口无法保留目标/模式身份；复用现有目标状态接口与固定 IPC 最适合当前切片。结果以纯文本显示 Markdown 原文，保留时间戳；富文本、证据跳转和历史枚举留在后续任务。

固定输入为 protocolVersion=1、mediaId（正安全整数的规范字符串）、goal（去首尾空白后非空，原值不超过500 UTF-16单元）、mode（四个固定枚举）。后台按当前会话核对归属。主进程只投影 mediaId/goal/mode/state/message/result；正文上限500000字符，HTTP总响应仍1MiB。401清空当前会话，403/404明确提示；旧账号响应拒绝；切换视频、编辑查询条件、退出或组件销毁均清空已显示内容并隔离迟到响应。

## 文件与验证步骤

- [x] 新增 desktop/tests/result-client.test.cjs、桥接用例与 Electron 结果面板用例，先记录缺少功能的失败。
- [x] 扩展 desktop/backend-client.cjs、backend-bridge.cjs、preload.cjs 的固定 analysisStatus；保持内存令牌与来源校验，不修改后端业务行为。
- [x] 新增 client/src/DesktopResult.vue，DesktopBackend.vue 列表接线；展示查询身份、未开始/排队/处理中/失败/完成、警告、纯文本正文和重试。
- [x] 实际 FastAPI 路由配隔离内存检查点验证归属、状态、目标与模式、失效；测试错误注入仅限自己的 fixture。
- [x] 构建、桌面回归及相关 Python 检查，更新学习卡、需求映射与进度；无个人账号登录冒充验收，无模型调用，无 Git 提交声明。

实际验收：桌面串行回归26项通过，相关Python46项通过（1条既有弃用警告），桌面/Web构建通过。初始缺方法/缺按钮、模式标签定位失败及并发隐藏窗口点击超时已保留，见学习卡与个人日志；测试调度改为串行，未扩大产品权限。

原始依据：现有 app/main.py::analysis_status、analysis_status.py、analysis_submit.py::normalize_goal/goal_digest、client/src/useAnalysisWorkspace.js。学习交付 docs/learning/DES-03b-result-reader.md，原始证据 .local/learning/DES-03b/。工程与用户学习状态分别记录。
