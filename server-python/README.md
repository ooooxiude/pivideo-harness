# pivideo-harness FastAPI 后端

`server-python` 是项目唯一后端实现，提供用户鉴权、媒体管理、异步视频分析、语音转写、证据检索、追问、失败任务管理和 Pi Agent 回调。

## 运行结构

- FastAPI/Uvicorn：HTTP API、SSE 和依赖生命周期
- MySQL：用户、媒体、Checkpoint 与失败任务台账
- Redis：登录会话、任务状态、配额、上传进度、热缓存和事件总线
- MinIO：视频、分片和证据帧对象
- RocketMQ：异步分析任务与失败主题
- Qdrant：长视频分段向量检索，可降级到本地排序
- FFmpeg/Tesseract：音频切分、关键帧抽取和中英文 OCR
- 外部模型服务：ASR、LLM 与 Embedding

## API

所有 JSON 接口使用 `{ "code": 0, "message": "success", "data": ... }` 信封。除注册、登录、健康检查和 Pi 内部回调外，接口均要求 Bearer 登录令牌。

### 健康与用户

- `GET /health`
- `POST /user/register`
- `POST /user/login`
- `POST /user/logout`

### 媒体

- `GET /media/list`：当前用户媒体列表
- `GET /media/playback?id=`：返回可播放地址
- `DELETE /media/delete?id=`：删除媒体及相关缓存、向量和对象
- `POST /media/upload`：普通文件上传
- `POST /media/upload-url`：通过在线视频 URL 导入
- `POST /media/init-upload`：初始化分片上传
- `GET /media/upload-status`：查询已上传分片
- `POST /media/upload-chunk`：上传单个分片
- `POST /media/complete-upload`：合并并登记媒体

### Video Agent

- `POST /analysis/route`：根据目标选择 `GENERAL`、`LEARNING`、`REVIEW` 或 `CREATION`
- `POST /analysis/ai`：提交异步分析任务
- `GET /analysis/analysis-status`：读取当前任务状态或结果
- `GET /analysis/analysis-events`：通过 SSE 订阅实时阶段
- `GET /analysis/agent-plan`：读取 Planner 任务
- `GET /analysis/agent-evaluation`：读取结构和证据质量评估
- `GET /analysis/agent-trace`：读取阶段耗时、调用和预算追踪
- `POST /analysis/agent-feedback`、`GET /analysis/agent-feedback`：保存或读取赞踩反馈
- `POST /analysis/agent-revise`：按用户调整后的计划重新执行
- `GET /analysis/evidence-search`：检索 ASR/OCR 时间戳证据
- `POST /analysis/follow-up`：基于视频上下文和历史继续追问

分析 Worker 执行视频上下文构建、混合检索以及 Planner → Executor → Critic 循环。视频级上下文和目标级结果写入 MySQL Checkpoint，Redis 用作热缓存。已保存阶段可恢复，重复提交会接管现有任务或复用结果。

### 转写与音频

- `POST /analysis/transcribe`：提交后台语音转写
- `GET /analysis/transcription-status`：读取转写状态
- `GET /analysis/transcription-events`：订阅转写 SSE
- `GET /analysis/download`：导出 MP3 音频流

转写任务使用有界进程内线程池；FFmpeg 按 60 秒切片，ASR 对临时网络错误和 429/5xx 做有限重试。结果只更新 `transcript_text`，避免覆盖并发产生的分析结果。

### 管理与 Pi Agent

- `GET /admin/failed-analysis`：管理员查看最近失败任务
- `POST /admin/failed-analysis/{id}/replay`：重新投递失败任务
- `POST /analysis/pi-agent/chat`：通用 Pi 对话
- `POST /analysis/pi-agent/video-search`：带媒体作用域的 Pi 检索
- `POST /internal/pi/tools/search-video-segments`：仅回环地址可用的 Pi 工具回调

Pi 回调使用 `PI_SERVICE_TOKEN` 与短期 HMAC 能力令牌校验用户和媒体作用域，不接收浏览器登录令牌。Pi 服务地址由 `PI_AGENT_URL` 配置；Pi 服务回调地址由 `PI_TOOL_URL` 配置。

## 安装与启动

先在项目根目录准备 `.env` 并启动中间件：

```powershell
Copy-Item .env.example .env
docker compose --env-file .env up -d
```

然后在本目录创建环境、安装依赖并初始化数据库：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.bootstrap
.\.venv\Scripts\python.exe -m app.doctor
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`app.bootstrap` 可重复执行，会保留已有数据并补齐当前结构。`app.doctor` 是只读就绪检查，不上传文件、不投递消息，也不调用付费模型。

只启动 Web 层进行接口检查时，可以临时禁用分析消费者：

```powershell
$env:ANALYSIS_WORKER_ENABLED = "false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 关键配置

- 数据库：`DB_URL`、`DB_USERNAME`、`DB_PASSWORD`
- Redis：`REDIS_HOST`、`REDIS_PORT`、`REDIS_DATABASE`、`REDIS_PASSWORD`
- MinIO：`MINIO_ENDPOINT`、`MINIO_ACCESS_KEY`、`MINIO_SECRET_KEY`、`MINIO_BUCKET`
- Qdrant：`QDRANT_ENABLED`、`QDRANT_URL`、`QDRANT_API_KEY`、`QDRANT_COLLECTION`
- RocketMQ：`ROCKETMQ_NAME_SERVER`、分析主题和消费组配置
- 模型：`SILICONFLOW_API_KEY`、`SILICONFLOW_BASE_URL`、`LLM_MODEL`、`EMBEDDING_MODEL`、`ASR_MODEL`
- 本机工具：`FFMPEG_DIR`、`OCR_COMMAND`、`YTDLP_PATH`
- Agent 预算：`AGENT_MAX_ROUNDS`、`AGENT_MAX_DURATION_MS`、`AGENT_MAX_ESTIMATED_TOKENS`、`AGENT_MAX_ESTIMATED_COST`
- Pi：`PI_AGENT_URL`、`PI_TOOL_URL`、`PI_SERVICE_TOKEN`

修改 `.env` 后应完整重启进程。OCR 需要 `chi_sim` 与 `eng` 语言数据；缺少 OCR 时语音分支仍可执行，但画面文本能力会降级。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests
```

测试使用替身隔离数据库、缓存、消息队列和模型请求；自动化通过不等于真实媒体与真实供应商服务已经完成端到端验收。
