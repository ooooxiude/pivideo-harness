# pivideo-harness

pivideo-harness 是面向长视频的知识助手，包含 Web 前端、浏览器扩展、FastAPI 后端和 Pi Agent。项目入口和设计文档见 [文档索引](docs/README.md)。

## 从源码启动

1. 按 [后端安装说明](server-python/README.md#安装与启动) 准备本地 `.env`、中间件和 FastAPI。
2. 按 [Web 前端说明](client/README.md) 安装依赖并启动开发服务。
3. 如需启用 Pi Agent，在项目根目录运行以下 PowerShell 命令。已存在的本地配置可直接使用。模型凭据通过 `.env` 中的 `SILICONFLOW_API_KEY` 提供。

   ```powershell
   if (-not (Test-Path pi-agent/models.json)) {
       Copy-Item pi-agent/models.example.json pi-agent/models.json
   }
   Set-Location pi-agent
   npm ci
   npm start
   ```

4. 浏览器扩展的加载方式见 [扩展说明](extension/README.md)。

## Step 193 工程中心记录

## 安装
基于 Step 189C–189E + Step 191 + Step 192A 和最后上传的 `src(2).zip/EngineeringCenter.vue`。先备份同名文件；解压本包，将 `client/`、`server-python/` 合并到项目根目录（不要删除原目录）。

- `client/src/EngineeringCenter.vue`：完整替换，保留原 MCP、Skill、Harness 视图，更新治理能力清单、增加评估和故障注入入口。
- `client/src/EngineeringMetrics.vue`：新增实时账本评估、实验报告展示组件。
- `server-python/app/engineering_dashboard.py`：新增两个只读 API。
- `server-python/app/main.py`：以 Step 189C 已部署的 main.py 为基准，仅增加 router 导入与注册各一行。如果你自行修改过 main.py，不要覆盖整个文件；将新增的 `from .engineering_dashboard import router as engineering_dashboard_router` 放在 `from .run_ledger import ...` 后，将 `app.include_router(engineering_dashboard_router)` 放在 `app.include_router(run_ledger_router)` 后即可。
- `server-python/tests/test_engineering_dashboard.py`：新增回归测试。

前置：已有 Step 191 `scripts/evaluation/`，以及 Step 192A 修复后的 `scripts/fault_injection/observe.py`。保留这些脚本和 `evaluation-results/`。无需修改 `.env`、数据库、Pi Agent 或 App.vue；重启 FastAPI 和 Vue 开发服务即可。Pi Agent 无需因为本次更新重启。

## 打开页面
原有窄侧边栏工程中心 → Harness 治理。新增两个标签：Agent Evaluation、Fault Injection。原有治理机制、资源预算、运行账本、执行架构仍在。主页三项工程入口和视频工作台不变。

### Evaluation
选择视频（全部视频仅表示当前登录账号的账本）及时间范围（默认最近30天），即可重新读取 MySQL 一致性只读快照，调用 Step 191 原有 `read_database()` 与 `build_report()`。登录账号由已有服务端 session 解析，视频归属校验复用 run_ledger；前端不提交 userId。最多1000条运行及1000条研究任务，超出时明确要求缩小范围，不截断。可导出 JSON、CSV 汇总、Markdown 汇总；逐次详细 CSV 继续使用 Step 191 CLI。

成功率分母含主动取消和历史故障；证据审核通过率独立统计。无样本或无计量值显示 N/A。历史版本混合数据不能直接做因果对比。

### Fault Injection
读取服务端 `server-python/evaluation-results/` 下既有的固定实验目录（不接受浏览器指定任意文件路径）：

- `step192-simulated/summary.json`：展示 FI-01 至 FI-10 实际记录状态；缺失/无效/未测试均不显示 PASS。
- `step192-crash-v3/before.json` 与 `after.json`：读取真实崩溃实验，使用 Step 192A 的 verifier 重新核对记录与原始断言。
- `step192-cancel/before.json` 与 `after.json`：同样验证真实主动取消与报告保护。如果尚未做实验，将显示待验收。

模拟测试摘要是项目部署级信息，任何登录用户可见其脱敏的编号、中文名称及状态；不返回命令、日志路径或测试原始输出。真实实验同时检查用户、视频归属及 run ID，只返回状态和断言摘要，不返回原始快照。它们是本地可信开发者实验记录，不是实时监控，也不是经过签名的防篡改审计证明。网页不会执行测试、关闭进程或制造故障。

## 验收命令（在项目根目录打开 Windows CMD，已有 .venv）

```
cd server-python
python -m unittest discover -s tests -p test_engineering_dashboard.py -v
python -m unittest scripts.evaluation.test_evaluate scripts.fault_injection.test_observe -v
```

前端目录可执行 `npm run build`（以已有项目 package.json 为准）。然后按原方式启动前端和后端。

1. 进入 Harness：确认新治理能力文字和已有运行账本正常显示。
2. Evaluation：选择测试视频 media_id=9、全部历史，检查数据与重新运行的 Step 191 CLI 口径相同。确认缺失值不是0，导出能用。
3. Fault Injection：在已有实验文件未被移动的情况下，预期十组模拟结果 PASS；真实崩溃展示已记录的11条断言及6/6工具凭证。未完成的取消实验显示待验收。以上是用户已完成的历史实验预期，并非前端硬编码结果。
4. 确认现有 MCP、Skill、智能问答和深度研究停止按钮仍可访问。

## 测试范围
本包新增13项测试（包括模拟认证/归属的独立 FastAPI 路由 HTTP 测试）；与既有 Step 191 的12项及 Step 192A 的10项合计35项测试通过。两个 Vue 文件通过 JavaScript 脚本语法检查与模板标签平衡检查。此环境缺少完整项目 Redis 依赖、Vue SFC 编译器，npm Registry DNS 不可用，未执行整站启动、完整 Vue 编译、真实 MySQL 联调及浏览器视觉验收。原始测试输出保存在开发环境本地。
