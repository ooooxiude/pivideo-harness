from .analysis_checkpoints import AnalysisCheckpoints
from .analysis_submit import goal_digest

CRITIC_WARNING = "分析已完成，但部分结论未通过 Critic 校验，请结合时间戳证据人工核验。"
BUDGET_MESSAGE = "分析已达到本次任务的时间或用量限制，请稍后重试"
STAGE_MESSAGES = {
    "QUEUED": "任务已排队",
    "VIDEO_CONTEXT": "正在解析视频语音和关键画面",
    "CONTEXT_COMPLETED": "正在解析视频语音和关键画面",
    "CHUNKS_COMPLETED": "正在检索与目标相关的视频证据",
    "AGENT_LOOP": "视频解析完成，正在检索证据并生成分析结果",
    "PLAN_COMPLETED": "Planner 已完成任务拆解",
    "EXECUTOR_STARTED": "Executor 正在生成结构化产物",
    "EXECUTOR_COMPLETED": "Executor 正在生成结构化产物",
    "CRITIC_STARTED": "Critic 正在核验结论和证据",
    "CRITIC_RETRY_REQUIRED": "正在根据 Critic 反馈补充证据",
    "EVIDENCE_REFRESHED": "正在根据 Critic 反馈补充证据",
    "RETRYING": "任务执行异常，正在自动重试",
}


def video_time(timestamp_ms: int) -> str:
    seconds = timestamp_ms // 1000
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


def result_to_markdown(result: dict) -> str:
    from .report_presentation import render_report
    return render_report(result)


def task_status(state: str, message: str, result: str | None = None) -> dict:
    return {"state": state, "result": result, "message": message}


class AnalysisStatusService:
    def __init__(self, repository, redis_client) -> None:
        self.checkpoints = AnalysisCheckpoints(repository, redis_client)
        self.redis = redis_client

    def current(self, media_id: int, goal: str, mode: str) -> dict:
        digest = goal_digest(goal, mode)
        from .research_execution import managed_status
        managed = managed_status(self, media_id, digest)
        if managed is not None:
            return managed
        return self.historical(media_id, digest)

    def historical(self, media_id: int, digest: str) -> dict:
        # Only formal SQL reports are read for goals created before the upgrade.
        from .analysis_checkpoints import parse_agent_state
        payload = self.checkpoints.repository.get_checkpoint_payload(media_id, f"goal:{digest}:result")
        completed = parse_agent_state(payload) if payload is not None else None
        if completed is not None and completed.get("result") is not None:
            markdown = result_to_markdown(completed["result"])
            if (completed.get("critique") or {}).get("passed") is True:
                return task_status("COMPLETED", "任务完成", markdown)
            return task_status("COMPLETED", CRITIC_WARNING, "> **结果提示：** " + CRITIC_WARNING + "\n\n" + markdown)
        return task_status("NOT_STARTED", "尚未提交分析任务")
