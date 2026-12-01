import logging
import json
from collections.abc import Callable
from contextlib import ExitStack, asynccontextmanager
import anyio
from anyio import from_thread
from .pi_agent import PiInternalContextRequest
from .evidence_search import get_segment_context
from .pi_agent import PiInternalTaskRequest, PiInternalAnalysisStatusRequest
from .pi_agent import PiInternalHistoryRequest, PiInternalReportRequest
from .research_memory import ResearchMemoryService


from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from uuid import UUID

from .auth import (
    AuthError,
    DuplicateUserError,
    LoginRequest,
    RegisterRequest,
    SessionStore,
    UserRepository,
    login_user,
    register_user,
)
from .database import get_failed_task_repository, get_media_repository, get_user_repository
from .failed_analysis import FailedAnalysisService, FailedTaskRepository, failed_task_view, require_admin
from .pi_agent import (
    PiChatRequest, PiVideoSearchRequest, PiInternalSearchRequest, PiProgressRequest, PiReviewRequest,
    get_pi_agent_client, get_pi_capability_service,
)
from .analysis_route import ModeClassifier, ModeRouter, RouteRequest, get_mode_classifier
from .analysis_submit import (
    AnalysisSubmissionService, AnalysisSubmitError, DEFAULT_GOAL, goal_digest, normalize_goal, normalize_mode,
)
from .analysis_status import AnalysisStatusService
from .analysis_history import history_item
from .analysis_worker import create_analysis_worker
from .analysis_checkpoints import AnalysisCheckpoints
from .agent_feedback import AgentFeedbackRequest, AgentFeedbackService
from .agent_evaluation import AgentEvaluationService
from .agent_trace import AgentTraceService
from .evidence_models import get_retrieval_model
from .evidence_search import EvidenceSearchService, normalize_query, require_ai_quota
from .qdrant import get_vector_store
from .agent_budget import BudgetExceeded
from .agent_loop import enforce_critique, valid_plan, valid_result
from .follow_up import FollowUpService, normalize_follow_up_text
from .follow_up_models import normalize_result
from .analysis_status import STAGE_MESSAGES
from .rocketmq import RocketMQPublisher, get_analysis_publisher
from .chunk_upload import ChunkUploadService, UploadConflictError
from .media import MediaAccessError, MediaRepository, media_summary, owned_media_source
from .media_delete import MediaDeletionService, QdrantMediaCleaner, get_vector_cleaner
from .media_ingest import (
    MediaFileIngestService,
    MediaUploadTooLarge,
    MediaUrlIngestService,
    VideoUrlDownloader,
    get_video_downloader,
)
from .session import get_session_store
from .storage import MinioSourceResolver, get_source_resolver
from .task_events import RedisTaskEventSource, TaskEventResponse, get_task_event_source
from .transcription_status import TranscriptionStatusService
from .audio_export import AudioExporter, TemporaryAudioResponse, audio_filename, get_audio_exporter
from .asr import get_transcriber
from .transcription_tasks import (
    TranscriptionRuntimeState, TranscriptionWorker, get_transcription_dispatcher, shutdown_transcription_dispatcher,
)
from .run_ledger import router as run_ledger_router, claim_quick_run
from .engineering_dashboard import router as engineering_dashboard_router

logger = logging.getLogger(__name__)


def ok(data: object = None) -> dict:
    return {"code": 0, "message": "success", "data": data}


def error(code: int, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message, "data": None},
    )

@asynccontextmanager
async def lifespan(app):
    worker = create_analysis_worker()
    if worker is not None:
        worker.start()
    try:
        yield
    finally:
        if worker is not None:
            await anyio.to_thread.run_sync(worker.shutdown)
        await anyio.to_thread.run_sync(shutdown_transcription_dispatcher)


app = FastAPI(
    title="pivideo-harness Backend",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(run_ledger_router)
app.include_router(engineering_dashboard_router)

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc: RequestValidationError):
    details = []
    for item in exc.errors():
        if item["type"] in ("json_invalid", "feedback_json_invalid", "pi_json_invalid") or item["loc"] == ("body",):
            return error(40000, "请求参数不合法", 400)
        if item["loc"][0] in ("query", "path"):
            return error(40000, "请求参数不合法", 400)
        field = ""
        for part in item["loc"][1:]:
            field += f"[{part}]" if isinstance(part, int) else ("." if field else "") + str(part)
        message = item["msg"].removeprefix("Value error, ")
        if item["type"] == "missing":
            message = "不能为空"
        details.append(f"{field}: {message}")
    return error(40001, "; ".join(details) or "请求参数校验失败", 400)


@app.exception_handler(AuthError)
async def auth_error_handler(request, exc: AuthError):
    return error(exc.code, str(exc), exc.status_code)


@app.exception_handler(MediaAccessError)
async def media_access_error_handler(request, exc: MediaAccessError):
    return error(exc.code, str(exc), exc.status_code)


@app.exception_handler(MediaUploadTooLarge)
async def media_upload_too_large_handler(request, exc: MediaUploadTooLarge):
    return error(41300, "上传文件或请求体超过大小限制，请使用分片上传或压缩文件", 413)


@app.exception_handler(UploadConflictError)
async def upload_conflict_handler(request, exc: UploadConflictError):
    return error(40900, str(exc), 409)


@app.exception_handler(AnalysisSubmitError)
async def analysis_submit_error_handler(request, exc: AnalysisSubmitError):
    return error(exc.code, str(exc), exc.status_code)


@app.exception_handler(BudgetExceeded)
async def budget_error_handler(request, exc: BudgetExceeded):
    return error(42200, str(exc), 422)


@app.exception_handler(Exception)
async def internal_error_handler(request, exc: Exception):
    logger.exception("unhandled_request_error", exc_info=exc)
    return error(50000, "服务暂时不可用", 500)


@app.exception_handler(405)
async def method_not_allowed_handler(request, exc):
    return error(40000, "请求方法不被支持", 405)


@app.get("/health")
async def health():
    return ok("UP")


@app.post("/user/register")
def register(
    request: RegisterRequest,
    repository_factory: Callable[[], UserRepository] = Depends(get_user_repository),
):
    repository = repository_factory()
    try:
        return ok(register_user(request, repository))
    except DuplicateUserError as exc:
        return error(40900, str(exc), 409)
    except ValueError as exc:
        return error(40000, str(exc), 400)
    finally:
        repository.close()


@app.post("/user/login")
def login(
    request: LoginRequest,
    repository_factory: Callable[[], UserRepository] = Depends(get_user_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    session_store = session_store_factory()
    try:
        return ok(login_user(request, repository_factory, session_store))
    except AuthError as exc:
        return error(exc.code, str(exc), exc.status_code)
    finally:
        session_store.close()


@app.post("/user/logout")
def logout(
    authorization: str | None = Header(default=None),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    session_store = session_store_factory()
    try:
        session_store.resolve_user(authorization)
        session_store.revoke_session(authorization)
        return ok()
    except AuthError as exc:
        return error(exc.code, str(exc), exc.status_code)
    finally:
        session_store.close()


def current_user_id(
    authorization: str | None = Header(default=None),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
) -> int:
    session_store = session_store_factory()
    try:
        return session_store.resolve_user(authorization)
    finally:
        session_store.close()


@app.post("/analysis/route")
def analysis_route(
    request: RouteRequest,
    user_id: int = Depends(current_user_id),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    classifier_factory: Callable[[], ModeClassifier] = Depends(get_mode_classifier),
):
    session_store = session_store_factory()
    try:
        return ok(ModeRouter(session_store.client, classifier_factory).route(request.goal, user_id))
    finally:
        session_store.close()

#负责“检查请求并交给任务提交服务”
@app.post("/analysis/ai")
def analysis_ai(
    #接收界面传来的信息
    media_id: str | None = Query(default=None, alias="id"),
    goal: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    form_id: str | None = Form(default=None, alias="id"),
    form_goal: str | None = Form(default=None, alias="goal"),
    form_mode: str | None = Form(default=None, alias="mode"),
    #取得已验证的用户身份
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    publisher_factory: Callable[[], RocketMQPublisher] = Depends(get_analysis_publisher),
):
    #整理并检查参数
    resolved_id = media_id if media_id is not None else form_id
    resolved_goal = goal if goal is not None else form_goal
    resolved_mode = mode if mode is not None else form_mode
    try:
        parsed_id = int(resolved_id) if resolved_id is not None else None
        if parsed_id is None or not -(2**63) <= parsed_id < 2**63:
            return error(40000, "请求参数不合法", 400)
    except ValueError:
        return error(40000, "请求参数不合法", 400)
    try:
        normalized_goal = normalize_goal(resolved_goal or DEFAULT_GOAL)
        normalized_mode = normalize_mode(resolved_mode)
    except ValueError as exc:
        return error(40000, str(exc), 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        try:
            #把请求交给任务提交服务
            submission = AnalysisSubmissionService(repository, session_store.client, publisher_factory)
            status = submission.submit(parsed_id, normalized_goal, normalized_mode, user_id)
        except ValueError as exc:
            return error(40000, str(exc), 400)
    #将受理结果返回界面
    task_id = getattr(submission, "task_id", None)
    return JSONResponse(status_code=status, content=ok({"taskId": task_id} if task_id else None))


@app.post("/analysis/research-tasks/{task_id}/stop")
def stop_research(task_id: UUID, mediaId: int = Query(gt=0),
                  user_id: int = Depends(current_user_id),
                  repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository)):
    from .research_tasks import ResearchTasks, ResearchConflict, ResearchNotFound
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(mediaId), user_id)
        try:
            state = ResearchTasks().stop(str(task_id), user_id, mediaId)
        except ResearchNotFound:
            return error(40400, "研究任务不存在", 404)
        except ResearchConflict:
            return error(40900, "任务已结束，无法取消，请刷新状态", 409)
    return ok({"taskId": str(task_id), "researchStatus": state})


@app.get("/analysis/analysis-status")
def analysis_status(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    goal: str = Query(),
    mode: str | None = Query(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        try:
            normalized_goal = normalize_goal(goal)
            normalized_mode = normalize_mode(mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        return ok(AnalysisStatusService(repository, session_store.client).current(
            id, normalized_goal, normalized_mode
        ))


@app.get("/analysis/history")
def analysis_history(
    offset: int = Query(default=0, ge=0, le=1000000),
    limit: int = Query(default=20, ge=1, le=50),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
):
    repository = repository_factory()
    try:
        rows = repository.list_analysis_history(user_id, limit + 1, offset)
        return ok({"items": [history_item(row) for row in rows[:limit]], "hasMore": len(rows) > limit})
    finally:
        repository.close()


@app.get("/analysis/history/{media_id}/{digest}")
def analysis_history_detail(
    media_id: int = Path(ge=1, le=2**63 - 1),
    digest: str = Path(pattern=r"^[a-f0-9]{64}$"),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
):
    repository = repository_factory()
    try:
        media = repository.get_by_id(media_id)
        owned_media_source(media, user_id)
        payload = repository.get_checkpoint_payload(media_id, f"goal:{digest}:result")
        if payload is None:
            return error(40400, "该分析记录已不存在，请刷新历史记录", 404)
        # Timestamp is supplied by the list; the detail reads only this saved result.
        return ok(history_item({"media_id": media_id, "checkpoint_key": f"goal:{digest}:result",
                                "filename": media["filename"], "payload": payload, "updated_at": ""}, detail=True))
    finally:
        repository.close()


@app.post("/analysis/agent-feedback")
def save_agent_feedback(
    feedback: AgentFeedbackRequest,
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    if feedback.rating is not None and feedback.rating not in (-1, 1):
        return error(40000, "rating 只能是 -1 或 1", 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(feedback.mediaId), user_id)
        try:
            mode = normalize_mode(feedback.mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        AgentFeedbackService(session_store.client).save(feedback.normalized(mode))
    return ok()


@app.post("/analysis/agent-revise")
def revise_agent_result(
    feedback: AgentFeedbackRequest,
    mode: str | None = Query(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    publisher_factory: Callable[[], RocketMQPublisher] = Depends(get_analysis_publisher),
):
    if feedback.rating is not None and feedback.rating not in (-1, 1):
        return error(40000, "rating 只能是 -1 或 1", 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(feedback.mediaId), user_id)
        try:
            normalized_mode = normalize_mode(mode if mode and mode.strip() else feedback.mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        status = AnalysisSubmissionService(repository, session_store.client, publisher_factory).revise(
            feedback.normalized(normalized_mode), user_id
        )
    return JSONResponse(status_code=status, content=ok())


@app.get("/analysis/agent-feedback")
def load_agent_feedback(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        return ok(AgentFeedbackService(session_store.client).load(id))


@app.get("/analysis/agent-plan")
def agent_plan(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    goal: str = Query(),
    mode: str | None = Query(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        try:
            normalized_goal = normalize_goal(goal)
            normalized_mode = normalize_mode(mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        return ok(AnalysisCheckpoints(repository, session_store.client).load_plan(
            id, goal_digest(normalized_goal, normalized_mode)
        ))


@app.get("/analysis/agent-evaluation")
def agent_evaluation(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    goal: str = Query(),
    mode: str | None = Query(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        try:
            normalized_goal = normalize_goal(goal)
            normalized_mode = normalize_mode(mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        return ok(AgentEvaluationService(repository, session_store.client).evaluate(
            id, normalized_goal, normalized_mode
        ))


@app.get("/analysis/agent-trace")
def agent_trace(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    goal: str = Query(),
    mode: str | None = Query(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        try:
            normalized_goal = normalize_goal(goal)
            normalized_mode = normalize_mode(mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        return ok(AgentTraceService(session_store.client).latest(id, normalized_goal, normalized_mode))


@app.post("/analysis/follow-up")
def follow_up(
    id: str | None = Query(default=None),
    question: str | None = Query(default=None),
    goal: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    form_id: str | None = Form(default=None, alias="id"),
    form_question: str | None = Form(default=None, alias="question"),
    form_goal: str | None = Form(default=None, alias="goal"),
    form_mode: str | None = Form(default=None, alias="mode"),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    client_factory: Callable = Depends(get_pi_agent_client),
    capability_factory: Callable = Depends(get_pi_capability_service),
):
    resolved_id = id if id is not None else form_id
    resolved_question = question if question is not None else form_question
    resolved_goal = goal if goal is not None else form_goal
    resolved_mode = mode if mode is not None else form_mode
    try:
        parsed_id = int(resolved_id) if resolved_id is not None else None
        if parsed_id is None or not -(2**63) <= parsed_id < 2**63 or resolved_question is None:
            return error(40000, "请求参数不合法", 400)
    except ValueError:
        return error(40000, "请求参数不合法", 400)
    try:
        normalized_question = normalize_follow_up_text(resolved_question, "追问内容")
        normalized_goal = normalize_follow_up_text(resolved_goal, "原始分析目标") if resolved_goal and resolved_goal.strip() else None
    except ValueError as exc:
        return error(40000, str(exc), 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(parsed_id), user_id)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        context = AnalysisCheckpoints(repository, session_store.client).load_context(parsed_id)
        if context is None:
            return error(40900, "视频内容尚未解析完成，请先完成一次 Video Agent 分析", 409)
        require_ai_quota(session_store.client, user_id)
        try:
            normalized_mode = normalize_mode(resolved_mode)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        return ok(FollowUpService(repository, session_store.client, client_factory, capability_factory).follow_up(
            parsed_id, normalized_goal, normalized_question, normalized_mode, context, user_id
        ))


@app.get("/analysis/evidence-search")
def evidence_search(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    query: str = Query(),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    model_factory: Callable = Depends(get_retrieval_model),
    vector_factory: Callable = Depends(get_vector_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        context = AnalysisCheckpoints(repository, session_store.client).load_context(id)
        if context is None:
            return error(40900, "视频内容尚未解析完成，请先完成一次 Video Agent 分析", 409)
        require_ai_quota(session_store.client, user_id)
        try:
            normalized_query = normalize_query(query)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        return ok(EvidenceSearchService(repository, session_store.client, model_factory, vector_factory).search(
            id, normalized_query, context
        ))


@app.get("/analysis/analysis-events")
def analysis_events(
    request: Request,
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    goal: str = Query(),
    mode: str | None = Query(default=None),
    taskId: UUID | None = Query(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    from .research_execution import managed_status
    from .research_tasks import ResearchNotFound
    from .research_stream import stream_managed, encode_event
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(id), user_id)
        try:
            digest = goal_digest(normalize_goal(goal), normalize_mode(mode))
        except ValueError as exc:
            return error(40000, str(exc), 400)
        store = session_store_factory()
        stack.callback(store.close)
        service = AnalysisStatusService(repository, store.client)
        try:
            managed = managed_status(service, id, digest, str(taskId) if taskId else None)
        except ResearchNotFound:
            return error(40400, "研究任务不存在", 404)
        if managed is None:
            if taskId is not None:
                return error(40400, "研究任务不存在", 404)
            initial = service.historical(id, digest)
            if initial["state"] == "NOT_STARTED":
                return error(40400, "尚未提交分析任务", 404)
            # Historic reports remain readable, but cannot start a legacy execution.
            async def historical_event():
                yield encode_event(initial)
            stream = historical_event()
        else:
            bound_id = managed['taskId']
            def snapshot():
                with ExitStack() as resources:
                    repo = repository_factory()
                    resources.callback(repo.close)
                    owned_media_source(repo.get_by_id(id), user_id)
                    session = session_store_factory()
                    resources.callback(session.close)
                    return managed_status(AnalysisStatusService(repo, session.client), id, digest, bound_id)
            stream = stream_managed(managed, snapshot, request.is_disconnected)
    return StreamingResponse(stream, media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache", "X-Accel-Buffering":"no"})


@app.post("/analysis/pi-agent/chat")
def pi_agent_chat(
    body: PiChatRequest,
    user_id: int = Depends(current_user_id),
    client_factory: Callable = Depends(get_pi_agent_client),
):
    return ok(client_factory().chat(body.prompt))


@app.post("/analysis/pi-agent/video-search")
def pi_agent_video_search(
    body: PiVideoSearchRequest,
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    client_factory: Callable = Depends(get_pi_agent_client),
    capability_factory: Callable = Depends(get_pi_capability_service),
):
    if body.mediaId <= 0:
        return error(40000, "mediaId must be positive", 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(body.mediaId), user_id)
        store = session_store_factory()
        stack.callback(store.close)
        require_ai_quota(store.client, user_id)
    capability = capability_factory().issue(user_id, body.mediaId)
    if body.requestId is not None:
        try:
            claim_quick_run(user_id, body.mediaId, body.requestId)
        except HTTPException as exc:
            return error(exc.status_code * 100, str(exc.detail), exc.status_code)
        return ok(client_factory().video_search(body.prompt, body.mediaId, capability, user_id, body.requestId))
    return ok(client_factory().video_search(body.prompt, body.mediaId, capability, user_id))


@app.post("/internal/pi/tools/search-video-segments")
def pi_internal_search(
    body: PiInternalSearchRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    model_factory: Callable = Depends(get_retrieval_model),
    vector_factory: Callable = Depends(get_vector_store),
):
    capability = capability_factory()
    capability.require_service(request.client.host if request.client else None, service_token,
                               forwarded=any(header in request.headers for header in ("forwarded", "x-forwarded-for", "x-real-ip")))
    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(body.mediaId), body.userId)
        store = session_store_factory()
        stack.callback(store.close)
        context = AnalysisCheckpoints(repository, store.client).load_context(body.mediaId)
        if context is None:
            return error(40900, "视频内容尚未解析完成，请先完成一次 Video Agent 分析", 409)
        return ok(EvidenceSearchService(repository, store.client, model_factory, vector_factory).search(
            body.mediaId, body.query.strip(), context, rewrite_query=False
        ))

@app.post("/internal/pi/tools/get-video-metadata")
def pi_internal_video_metadata(
    body: PiInternalSearchRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
):
    capability = capability_factory()

    capability.require_service(
        request.client.host if request.client else None,
        service_token,
        forwarded=any(
            header in request.headers
            for header in ("forwarded", "x-forwarded-for", "x-real-ip")
        ),
    )

    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)

    repository = repository_factory()

    try:
        row = repository.get_by_id(body.mediaId)
        owned_media_source(row, body.userId)

        summary = media_summary(row)

        return ok({
            "id": summary["id"],
            "filename": summary["filename"],
            "status": summary["status"],
            "uploadTime": summary["uploadTime"],
        })
    finally:
        repository.close()

@app.post("/internal/pi/tools/get-segment-context")
def pi_internal_segment_context(
    body: PiInternalContextRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable = Depends(get_session_store),
):
    capability = capability_factory()

    capability.require_service(
        request.client.host if request.client else None,
        service_token,
        forwarded=any(
            header in request.headers
            for header in ("forwarded", "x-forwarded-for", "x-real-ip")
        ),
    )

    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)

    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)

        owned_media_source(repository.get_by_id(body.mediaId), body.userId)

        store = session_store_factory()
        stack.callback(store.close)

        context = AnalysisCheckpoints(repository, store.client).load_context(body.mediaId)

        if context is None:
            return error(40900, "Video context unavailable", 409)

        try:
            result = get_segment_context(
                context,
                body.timestampMs,
                body.beforeMs,
                body.afterMs,
            )
        except ValueError as exc:
            return error(40000, str(exc), 400)

        return ok(result)

@app.post("/internal/pi/tools/get-transcription-status")
def pi_internal_transcription_status(
    body: PiInternalTaskRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable = Depends(get_session_store),
):
    capability = capability_factory()

    capability.require_service(
        request.client.host if request.client else None,
        service_token,
        forwarded=any(
            header in request.headers
            for header in ("forwarded", "x-forwarded-for", "x-real-ip")
        ),
    )

    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)

    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)

        media = repository.get_transcription_by_id(body.mediaId)
        owned_media_source(media, body.userId)

        store = session_store_factory()
        stack.callback(store.close)

        result = TranscriptionStatusService(store.client).current(media)

        return ok({
            "mediaId": body.mediaId,
            "state": result["state"],
            "message": result["message"],
        })

@app.post("/internal/pi/tools/get-analysis-status")
def pi_internal_analysis_status(
    body: PiInternalAnalysisStatusRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable = Depends(get_session_store),
):
    capability = capability_factory()

    capability.require_service(
        request.client.host if request.client else None,
        service_token,
        forwarded=any(
            header in request.headers
            for header in ("forwarded", "x-forwarded-for", "x-real-ip")
        ),
    )

    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)

    try:
        goal = normalize_goal(body.goal)
        mode = normalize_mode(body.mode)
    except ValueError as exc:
        return error(40000, str(exc), 400)

    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)

        owned_media_source(repository.get_by_id(body.mediaId), body.userId)

        store = session_store_factory()
        stack.callback(store.close)

        result = AnalysisStatusService(repository, store.client).current(
            body.mediaId, goal, mode
        )

        return ok({
            "mediaId": body.mediaId,
            "state": result["state"],
            "message": result["message"],
        })

@app.post("/internal/pi/tools/get-analysis-history")
def pi_internal_analysis_history(
    body: PiInternalHistoryRequest,
    request: Request,
    service_token: str | None = Header(
        default=None,
        alias="x-agent-service-token",
    ),
    capability_factory: Callable = Depends(
        get_pi_capability_service,
    ),
    repository_factory: Callable[[], MediaRepository] = Depends(
        get_media_repository,
    ),
):
    capability = capability_factory()

    capability.require_service(
        request.client.host if request.client else None,
        service_token,
        forwarded=any(
            header in request.headers
            for header in (
                "forwarded",
                "x-forwarded-for",
                "x-real-ip",
            )
        ),
    )

    if not capability.verify(
        body.capability,
        body.userId,
        body.mediaId,
    ):
        return error(40300, "invalid capability", 403)

    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)

        owned_media_source(
            repository.get_by_id(body.mediaId),
            body.userId,
        )

        result = ResearchMemoryService(repository).list_history(
            body.userId,
            body.mediaId,
            body.limit,
            body.offset,
        )

        return ok(result)

@app.post("/internal/pi/tools/get-analysis-report")
def pi_internal_analysis_report(
    body: PiInternalReportRequest,
    request: Request,
    service_token: str | None = Header(
        default=None,
        alias="x-agent-service-token",
    ),
    capability_factory: Callable = Depends(
        get_pi_capability_service,
    ),
    repository_factory: Callable[[], MediaRepository] = Depends(
        get_media_repository,
    ),
):
    capability = capability_factory()

    capability.require_service(
        request.client.host if request.client else None,
        service_token,
        forwarded=any(
            header in request.headers
            for header in (
                "forwarded",
                "x-forwarded-for",
                "x-real-ip",
            )
        ),
    )

    if not capability.verify(
        body.capability,
        body.userId,
        body.mediaId,
    ):
        return error(40300, "invalid capability", 403)

    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)

        media = repository.get_by_id(body.mediaId)

        owned_media_source(media, body.userId)

        try:
            result = ResearchMemoryService(repository).get_report(
                body.mediaId,
                body.digest,
                media["filename"],
            )
        except ValueError:
            return error(
                40900,
                "Saved analysis report is unavailable",
                409,
            )

        if result is None:
            return error(
                40400,
                "Saved analysis report not found",
                404,
            )

        return ok(result)

@app.post("/internal/pi/runs/progress")
def pi_internal_progress(
    body: PiProgressRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    capability = capability_factory()
    capability.require_service(request.client.host if request.client else None, service_token,
                               forwarded=any(header in request.headers for header in ("forwarded", "x-forwarded-for", "x-real-ip")))
    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)
    try:
        mode = normalize_mode(body.mode)
    except ValueError as exc:
        return error(40000, str(exc), 400)
    if body.stage not in {"PLAN_COMPLETED", "EXECUTOR_STARTED", "EXECUTOR_COMPLETED", "CRITIC_STARTED",
                          "CRITIC_PASSED", "CRITIC_RETRY_REQUIRED"}:
        return error(40000, "invalid progress stage", 400)
    if body.plan is not None and (body.stage != "PLAN_COMPLETED" or not valid_plan(body.plan)):
        return error(40000, "invalid Pi plan", 400)
    digest = goal_digest(body.goal, mode)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(body.mediaId), body.userId)
        store = session_store_factory()
        stack.callback(store.close)
        checkpoints = AnalysisCheckpoints(repository, store.client)
        from .research_tasks import ResearchTasks, ResearchNotFound, ResearchConflict
        try:
            ResearchTasks().progress(str(body.researchTaskId),body.userId,body.mediaId,digest,body.stage,body.plan)
        except (ResearchNotFound, ResearchConflict):
            return error(40900, "研究任务已停止或失去执行资格", 409)
        key = f"agent:checkpoint:{body.mediaId}:goal:{digest}"
        checkpoints._evict(key,"stage")
        if body.plan is not None:
            checkpoints._evict(key,"plan")
    return ok()


@app.post("/internal/pi/runs/validate")
def pi_internal_validate(
    body: PiReviewRequest,
    request: Request,
    service_token: str | None = Header(default=None, alias="x-agent-service-token"),
    capability_factory: Callable = Depends(get_pi_capability_service),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    capability = capability_factory()
    capability.require_service(request.client.host if request.client else None, service_token,
                               forwarded=any(header in request.headers for header in ("forwarded", "x-forwarded-for", "x-real-ip")))
    if not capability.verify(body.capability, body.userId, body.mediaId):
        return error(40300, "invalid capability", 403)
    try:
        mode = normalize_mode(body.mode)
        result = normalize_result(body.result)
        if not valid_result(result, mode):
            return error(40000, "invalid Pi result", 400)
    except (TypeError, ValueError) as exc:
        return error(40000, str(exc), 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(body.mediaId), body.userId)
        store = session_store_factory()
        stack.callback(store.close)
        context = AnalysisCheckpoints(repository, store.client).load_context(body.mediaId)
        if context is None:
            return error(40900, "视频内容尚未解析完成", 409)
        return ok(enforce_critique(context, result, body.critique, mode))


@app.get("/admin/failed-analysis")
def latest_failed_analysis(
    user_id: int = Depends(current_user_id),
    user_repository_factory: Callable[[], UserRepository] = Depends(get_user_repository),
    task_repository_factory: Callable[[], FailedTaskRepository] = Depends(get_failed_task_repository),
):
    require_admin(user_id, user_repository_factory)
    with ExitStack() as stack:
        repository = task_repository_factory()
        stack.callback(repository.close)
        return ok([failed_task_view(row) for row in repository.latest()])


@app.post("/admin/failed-analysis/{id}/replay")
def replay_failed_analysis(
    id: int = Path(ge=-(2**63), le=2**63 - 1),
    user_id: int = Depends(current_user_id),
    user_repository_factory: Callable[[], UserRepository] = Depends(get_user_repository),
    task_repository_factory: Callable[[], FailedTaskRepository] = Depends(get_failed_task_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    publisher_factory: Callable[[], RocketMQPublisher] = Depends(get_analysis_publisher),
):
    require_admin(user_id, user_repository_factory)
    with ExitStack() as stack:
        repository = task_repository_factory()
        stack.callback(repository.close)
        store = session_store_factory()
        stack.callback(store.close)
        FailedAnalysisService(repository, store.client, publisher_factory).replay(id)
    return JSONResponse(status_code=202, content=ok())


@app.post("/analysis/transcribe")
def transcribe(
    id: str | None = Query(default=None),
    form_id: str | None = Form(default=None, alias="id"),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
    transcriber_factory: Callable = Depends(get_transcriber),
    dispatcher_factory: Callable = Depends(get_transcription_dispatcher),
):
    resolved_id = id if id is not None else form_id
    try:
        parsed_id = int(resolved_id) if resolved_id is not None else None
        if parsed_id is None or not -(2**63) <= parsed_id < 2**63:
            return error(40000, "请求参数不合法", 400)
    except ValueError:
        return error(40000, "请求参数不合法", 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        owned_media_source(repository.get_by_id(parsed_id), user_id)
    with ExitStack() as stack:
        store = session_store_factory()
        stack.callback(store.close)
        runtime = TranscriptionRuntimeState(store.client)
        if not runtime.queue(parsed_id):
            return error(40900, "文字提取任务正在处理中", 409)
        try:
            worker = TranscriptionWorker(repository_factory, session_store_factory, resolver_factory, transcriber_factory)
            dispatcher_factory().submit(lambda: worker.run(parsed_id))
        except Exception:
            runtime.reject(parsed_id)
            logger.warning("transcription_dispatch_rejected media_id=%s user_id=%s", parsed_id, user_id)
            return error(50300, "任务队列已满，请稍后重试", 503)
    return JSONResponse(status_code=202, content=ok())


@app.get("/analysis/download")
def download_audio(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
    exporter_factory: Callable[[], AudioExporter] = Depends(get_audio_exporter),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        media = repository.get_by_id(id)
        source = owned_media_source(media, user_id)
        filename = audio_filename(media.get("filename"))
    readable = resolver_factory().readable_source(source)
    output = exporter_factory().export_mp3(readable)
    return TemporaryAudioResponse(output, filename)


@app.get("/analysis/transcription-status")
def transcription_status(
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        media = repository.get_transcription_by_id(id)
        owned_media_source(media, user_id)
        session_store = session_store_factory()
        stack.callback(session_store.close)
        return ok(TranscriptionStatusService(session_store.client).current(media))


@app.get("/analysis/transcription-events")
def transcription_events(
    request: Request,
    id: int = Query(ge=-(2**63), le=2**63 - 1),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    source_factory: Callable[[], RedisTaskEventSource] = Depends(get_task_event_source),
):
    source = None
    try:
        with ExitStack() as stack:
            repository = repository_factory()
            stack.callback(repository.close)
            owned_media_source(repository.get_by_id(id), user_id)
        source = source_factory()
        from_thread.run(source.subscribe)
        # A fresh connection avoids the ownership query's repeatable-read snapshot
        # hiding a transcript committed just before subscription registration.
        with ExitStack() as stack:
            repository = repository_factory()
            stack.callback(repository.close)
            media = repository.get_transcription_by_id(id)
            owned_media_source(media, user_id)
            session_store = session_store_factory()
            stack.callback(session_store.close)
            initial = {**TranscriptionStatusService(session_store.client).current(media), "stage": "TRANSCRIPTION"}
        return TaskEventResponse(source, f"transcription:{id}:default", initial, request.is_disconnected)
    except BaseException:
        if source is not None:
            from_thread.run(source.close)
        raise


@app.get("/media/list")
def media_list(
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
):
    repository = repository_factory()
    try:
        return ok([media_summary(row) for row in repository.list_by_user(user_id)])
    finally:
        repository.close()


@app.get("/media/playback")
def media_playback(
    id: int = Query(),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
):
    repository = repository_factory()
    try:
        source = owned_media_source(repository.get_by_id(id), user_id)
    finally:
        repository.close()
    return ok(resolver_factory().readable_source(source))


@app.delete("/media/delete")
def media_delete(
    id: int = Query(),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
    vector_factory: Callable[[], QdrantMediaCleaner] = Depends(get_vector_cleaner),
):
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        redis_store = session_store_factory()
        stack.callback(redis_store.close)
        MediaDeletionService(
            repository, redis_store.client, resolver_factory(), vector_factory()
        ).delete(id, user_id)
    return ok()


@app.post("/media/upload-url")
def media_upload_url(
    url: str | None = Form(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
    downloader_factory: Callable[[], VideoUrlDownloader] = Depends(get_video_downloader),
):
    if url is None:
        return error(40000, "请求参数不合法", 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        redis_store = session_store_factory()
        stack.callback(redis_store.close)
        try:
            summary = MediaUrlIngestService(
                repository, redis_store.client, resolver_factory(), downloader_factory()
            ).ingest(url, user_id)
        except ValueError as exc:
            return error(40000, str(exc), 400)
    return ok(summary)


@app.post("/media/upload")
def media_upload(
    file: UploadFile | None = File(default=None),
    user_id: int = Depends(current_user_id),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
):
    if file is None:
        return error(40000, "请求参数不合法", 400)
    with ExitStack() as stack:
        repository = repository_factory()
        stack.callback(repository.close)
        redis_store = session_store_factory()
        stack.callback(redis_store.close)
        try:
            summary = MediaFileIngestService(
                repository, redis_store.client, resolver_factory()
            ).ingest(file, user_id)
        except ValueError as exc:
            return error(40000, str(exc), 400)
    return ok(summary)


@app.post("/media/init-upload")
def media_init_upload(
    filename: str | None = Query(default=None),
    total_chunks: str | None = Query(default=None, alias="totalChunks"),
    form_filename: str | None = Form(default=None, alias="filename"),
    form_total_chunks: str | None = Form(default=None, alias="totalChunks"),
    user_id: int = Depends(current_user_id),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    resolved_filename = filename if filename is not None else form_filename
    raw_total_chunks = total_chunks if total_chunks is not None else form_total_chunks
    if resolved_filename is None or raw_total_chunks is None:
        return error(40000, "请求参数不合法", 400)
    try:
        parsed_total_chunks = int(raw_total_chunks)
    except ValueError:
        return error(40000, "请求参数不合法", 400)
    session_store = session_store_factory()
    try:
        try:
            upload_id = ChunkUploadService(session_store.client).initialize(
                resolved_filename, parsed_total_chunks, user_id
            )
        except ValueError as exc:
            return error(40000, str(exc), 400)
        return ok(upload_id)
    finally:
        session_store.close()


@app.get("/media/upload-status")
def media_upload_status(
    upload_id: str = Query(alias="uploadId"),
    user_id: int = Depends(current_user_id),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
):
    session_store = session_store_factory()
    try:
        try:
            chunks = ChunkUploadService(session_store.client).uploaded_chunks(upload_id, user_id)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        return ok(chunks)
    finally:
        session_store.close()


@app.post("/media/upload-chunk")
def media_upload_chunk(
    file: UploadFile | None = File(default=None),
    upload_id: str | None = Form(default=None, alias="uploadId"),
    chunk_index: str | None = Form(default=None, alias="chunkIndex"),
    total_chunks: str | None = Form(default=None, alias="totalChunks"),
    query_upload_id: str | None = Query(default=None, alias="uploadId"),
    query_chunk_index: str | None = Query(default=None, alias="chunkIndex"),
    query_total_chunks: str | None = Query(default=None, alias="totalChunks"),
    user_id: int = Depends(current_user_id),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
):
    resolved_upload_id = query_upload_id if query_upload_id is not None else upload_id
    raw_chunk_index = query_chunk_index if query_chunk_index is not None else chunk_index
    raw_total_chunks = query_total_chunks if query_total_chunks is not None else total_chunks
    if file is None or resolved_upload_id is None or raw_chunk_index is None or raw_total_chunks is None:
        return error(40000, "请求参数不合法", 400)
    try:
        parsed_chunk_index = int(raw_chunk_index)
        parsed_total_chunks = int(raw_total_chunks)
    except ValueError:
        return error(40000, "请求参数不合法", 400)

    session_store = session_store_factory()
    try:
        try:
            ChunkUploadService(
                session_store.client, resolver_factory(), repository_factory
            ).upload_chunk(resolved_upload_id, parsed_chunk_index, parsed_total_chunks, file, user_id)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        return ok()
    finally:
        session_store.close()


@app.post("/media/complete-upload")
def media_complete_upload(
    upload_id: str | None = Query(default=None, alias="uploadId"),
    form_upload_id: str | None = Form(default=None, alias="uploadId"),
    user_id: int = Depends(current_user_id),
    session_store_factory: Callable[[], SessionStore] = Depends(get_session_store),
    repository_factory: Callable[[], MediaRepository] = Depends(get_media_repository),
    resolver_factory: Callable[[], MinioSourceResolver] = Depends(get_source_resolver),
):
    resolved_upload_id = upload_id if upload_id is not None else form_upload_id
    if resolved_upload_id is None:
        return error(40000, "请求参数不合法", 400)
    session_store = session_store_factory()
    try:
        try:
            summary = ChunkUploadService(
                session_store.client, resolver_factory(), repository_factory
            ).complete(resolved_upload_id, user_id)
        except ValueError as exc:
            return error(40000, str(exc), 400)
        return ok(summary)
    finally:
        session_store.close()
