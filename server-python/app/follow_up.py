import logging
from uuid import uuid4

from .agent_budget import AgentBudget, check_budget
from .agent_trace import SearchTrace
from .analysis_checkpoints import AnalysisCheckpoints
from .analysis_status import result_to_markdown
from .analysis_submit import goal_digest
from .evidence_search import _truncate

logger = logging.getLogger(__name__)


def normalize_follow_up_text(value: str, field: str) -> str:
    if not value.strip() or len(value.encode("utf-16-le")) // 2 > 500:
        raise ValueError(field + "不能为空且不能超过 500 字")
    return value.strip()


def contextual_question(original_goal: str | None, previous: dict | None, question: str,
                        history: list[str], evidence_summary: str) -> str:
    parts = ["这是对同一视频的继续追问。请结合原始视频证据和已有分析回答当前问题。\n"]
    if original_goal:
        parts.append("原始目标：" + original_goal + "\n")
    if previous and previous.get("result") is not None:
        parts.append("已有分析：" + _truncate(result_to_markdown(previous["result"]), 4000) + "\n")
    if history:
        parts.append("历史对话：\n" + "".join(item + "\n" for item in history))
    if evidence_summary.strip():
        parts.append("Function Calling 检索到的证据：\n" + evidence_summary + "\n")
    parts.append("当前追问：" + question)
    return "".join(parts)


class FollowUpService:
    def __init__(self, repository, redis_client, pi_client_factory, capability_factory):
        self.repository, self.redis = repository, redis_client
        self.pi_client_factory, self.capability_factory = pi_client_factory, capability_factory
        self.checkpoints = AnalysisCheckpoints(repository, redis_client)

    def follow_up(self, media_id: int, original_goal: str | None, question: str, mode: str,
                  context: dict, user_id: int | None = None) -> str:
        trace = SearchTrace(self.redis, media_id, question, mode)
        try:
            with AgentBudget(trace):
                previous = self.checkpoints.load_result(media_id, goal_digest(original_goal, mode)) if original_goal else None
                scoped_goal = original_goal or "__FOLLOW_UP_WITHOUT_ORIGINAL_GOAL__"
                history_key = f"followup:history:{media_id}:" + goal_digest(scoped_goal, mode)
                try:
                    history = self.redis.lrange(history_key, 0, 9) or []
                except Exception:
                    logger.warning("follow_up_history_read_failed media_id=%s", media_id)
                    history = []
                if user_id is None:
                    raise ValueError("Pi 追问需要用户身份")
                from .run_ledger import prepare_quick_run, claim_quick_run
                goal = contextual_question(original_goal, previous, question,
                                           [_truncate(item, 800) for item in history], "")
                capability = self.capability_factory().issue(user_id, media_id)
                check_budget("Pi follow-up")
                run_id = uuid4()
                prepare_quick_run(user_id, media_id, run_id)
                claim_quick_run(user_id, media_id, run_id)
                response = self.pi_client_factory().video_search(goal, media_id, capability, user_id, run_id)
                check_budget("Pi follow-up")
                answer = response.get("answer")
                if not isinstance(answer, str) or not answer.strip():
                    raise ValueError("Pi 追问未返回有效回答")
                try:
                    self.redis.rpush(history_key, "问：" + question + "\n答：" + answer)
                    self.redis.ltrim(history_key, -10, -1)
                    self.redis.expire(history_key, 7 * 86400)
                except Exception:
                    logger.warning("follow_up_history_write_failed media_id=%s", media_id)
                return answer
        finally:
            trace.flush()
