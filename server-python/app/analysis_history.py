"""Read saved reports directly from SQL; viewing history never starts analysis."""
import re

from .analysis_checkpoints import parse_agent_state
from .analysis_route import MODE_REASONS
from .analysis_status import CRITIC_WARNING, result_to_markdown
from .analysis_submit import goal_digest


def history_item(row: dict, *, detail: bool = False) -> dict:
    digest = row["checkpoint_key"].split(":")[1]
    updated = row["updated_at"]
    item = {"mediaId": row["media_id"], "digest": digest, "filename": row["filename"],
            "updatedAt": updated.isoformat() if hasattr(updated, "isoformat") else str(updated),
            "title": "无法读取的分析", "goal": "", "mode": None, "warning": False,
            "available": False}
    try:
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("invalid digest")
        state = parse_agent_state(row["payload"])
        if not state or state.get("result") is None:
            raise ValueError("missing result")
        mode = next((mode for mode in MODE_REASONS if goal_digest(state["goal"], mode) == digest), None)
        markdown = result_to_markdown(state["result"])
        warning = (state.get("critique") or {}).get("passed") is not True
        goal = state["goal"]
        if goal.startswith("这是对同一视频的继续追问。") and "当前追问：" in goal:
            goal = goal.rsplit("当前追问：", 1)[1]
        item.update(title=state["result"].get("title") or "未命名分析", goal=goal,
                    mode=mode, warning=warning, available=True)
        if detail:
            item["content"] = ("> **结果提示：** " + CRITIC_WARNING + "\n\n" if warning else "") + markdown
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        item["error"] = "这条已保存的分析暂时无法读取，请检查数据或稍后重试"
    return item
