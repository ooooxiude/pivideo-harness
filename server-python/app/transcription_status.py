import logging

from .analysis_status import task_status

logger = logging.getLogger(__name__)


class TranscriptionStatusService:
    def __init__(self, redis_client) -> None:
        self.redis = redis_client

    def current(self, media: dict) -> dict:
        media_id, transcript = media["id"], media.get("transcript_text")
        has_transcript = transcript is not None and bool(transcript.strip())
        active_key = f"transcription:active:{media_id}"
        try:
            state = self.redis.get(f"transcription:state:{media_id}")
            # Reruns take precedence over previously saved text only while active.
            if state in ("QUEUED", "PROCESSING") and self.redis.exists(active_key):
                return task_status(state, "文字提取任务已排队" if state == "QUEUED" else "正在提取文字")
        except Exception:
            if not has_transcript:
                raise
            logger.warning("transcription_state_read_failed_using_saved_text media_id=%s", media_id)
            return task_status("COMPLETED", "任务完成", transcript)
        if has_transcript:
            return task_status("COMPLETED", "任务完成", transcript)
        if state is None:
            return (task_status("PROCESSING", "正在提取文字") if self.redis.exists(active_key)
                    else task_status("NOT_STARTED", "尚未提交文字提取任务"))
        if state == "COMPLETED":
            return task_status("COMPLETED", "任务完成", transcript)
        if state == "FAILED":
            return task_status("FAILED", "文字提取失败，请稍后重试")
        if state in ("QUEUED", "PROCESSING"):
            return task_status("FAILED", "文字提取任务已中断，请重新提交")
        if state == "NOT_STARTED":
            return task_status("NOT_STARTED", "尚未提交文字提取任务")
        logger.warning("invalid_transcription_state media_id=%s", media_id)
        return task_status("NOT_STARTED", "任务状态不可用")
