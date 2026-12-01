# RELEASE-01.a GitHub 首次提交的隐私检查

## 任务卡

- 关联 [RELEASE-01](../prd/requirements.md#release-01-评测部署与运维--p0)。当前范围是首次源码快照和私有仓库，学习状态为 `awaiting_user_lab`。
- 使用本地 Git、假凭据和本地扫描。完整应用联调及产品发布按 RELEASE-01 的验收表另行执行。

## 场景与实现

`.gitignore` 影响尚未跟踪的文件。Git 暂存区决定下一次提交会写入哪些内容，`git ls-files` 可以复核暂存区清单。提交还会记录作者和提交者的邮箱，仓库级 `user.email` 可用 GitHub 的 `noreply` 地址。

本项目提交 `.env.example` 和 `pi-agent/models.example.json`。启动时从工作区的 `.env` 读取 API Key，Pi Agent 使用本地 `pi-agent/models.json`，Git 会跳过这些本地文件。提交之前扫描候选内容，排查配置样例、源码、文档和提交身份。私有仓库控制 GitHub 上的可见性，软件运行时产生的数据继续保存在本机。

## 已执行的检查

- `git status` 最初报告目录尚未初始化，磁盘上也未找到 `.gitignore`。建立空的 `main` 分支后，`git check-ignore` 确认真实 `.env`、本地模型配置和数据目录被排除，`.env.example` 仍可纳入。
- Gitleaks 的 GitHub 最新版本 API 首次返回限流。改用官方版本页下载并校验 SHA-256，确认 8.30.1 可运行。首轮候选扫描返回 0，随后人工路径检查仍发现文档中的本机用户名，已将相应路径改为通用示例。
- 从 Git 暂存区导出快照进行复扫，确认 305 个文件均在拟提交范围，Gitleaks 无命中。本地凭据的精确值对比只发现与测试视频编号及时间戳文本的巧合，提交身份使用仓库级 `noreply` 邮箱。
- 在 `pi-agent` 执行 `npm test`，113 项通过。模型配置测试从模板读取设置，通过回调捕获请求体，再主动中止请求。

## 实验 A 检查当前项目

在项目根目录运行以下只读命令。预计第一条列出忽略规则，第二条只列出可版本化的示例文件。

```powershell
git check-ignore -v -- .env pi-agent/models.json
git ls-files -- .env.example pi-agent/models.example.json
```

## 实验 B 在隔离仓库制造并恢复误暂存

进入 `.local/learning/RELEASE-01/sandbox` 下的新空目录并执行以下命令。第一次 `git ls-files -- .env` 预计列出 `.env`，移出暂存区后再次运行应无输出。

```powershell
git init -b main
Set-Content .env 'API_KEY=fake-local-exercise'
Set-Content .gitignore '.env'
git add -f -- .env
git ls-files -- .env
git rm --cached -- .env
git ls-files -- .env
git check-ignore -v -- .env
```

练习完成后可清理该隔离目录。练习的关键是看暂存区记录和本地文件是否仍存在。若真实凭据已推送到远端，应先吊销或轮换凭据，再处理历史中的副本。

## 独立练习、自测与参考

在隔离目录创建一个含假凭据的 `settings.local.json`，让它只留在工作区，同时让一份无凭据的配置样例可以提交。用 Git 命令验证两种文件各自的状态。

- 为什么已有跟踪记录的文件需要单独移出索引？
- 哪两种身份会留在 Git 提交元数据中？
- 下一项候选为核对远端可见性和 `main` 提交。实操完成可使用 [学习回执](README.md#用户完成回执)。

参考 [Git 忽略规则](https://git-scm.com/docs/gitignore)、[GitHub 提交邮箱](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address) 和 [Gitleaks 8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)。
