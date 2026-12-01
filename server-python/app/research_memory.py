from .analysis_history import history_item


MAX_REPORT_CHARS = 12000
MAX_GOAL_CHARS = 500
MAX_TITLE_CHARS = 200


def history_summary(item: dict) -> dict:
    goal = item.get("goal") or ""
    title = item.get("title") or ""

    available = item.get("available") is True

    return {
        "mediaId": item["mediaId"],
        "digest": item["digest"],
        "title": title[:MAX_TITLE_CHARS],
        "goal": goal[:MAX_GOAL_CHARS],
        "goalTruncated": len(goal) > MAX_GOAL_CHARS,
        "mode": item.get("mode"),
        "updatedAt": item.get("updatedAt"),
        "available": available,
        "warning": item.get("warning") if available else None,
    }


class ResearchMemoryService:
    def __init__(self, repository) -> None:
        self.repository = repository

    def list_history(
        self,
        user_id: int,
        media_id: int,
        limit: int = 5,
        offset: int = 0,
    ) -> dict:
        if not 1 <= limit <= 10:
            raise ValueError("Invalid history limit")

        if not 0 <= offset <= 1000000:
            raise ValueError("Invalid history offset")

        rows = self.repository.list_media_analysis_history(
            user_id,
            media_id,
            limit + 1,
            offset,
        )

        items = [
            history_summary(history_item(row))
            for row in rows[:limit]
        ]

        return {
            "mediaId": media_id,
            "items": items,
            "hasMore": len(rows) > limit,
            "offset": offset,
            "limit": limit,
        }

    def get_report(
        self,
        media_id: int,
        digest: str,
        filename: str,
    ) -> dict | None:
        payload = self.repository.get_checkpoint_payload(
            media_id,
            f"goal:{digest}:result",
        )

        if payload is None:
            return None

        item = history_item({
            "media_id": media_id,
            "checkpoint_key": f"goal:{digest}:result",
            "filename": filename,
            "payload": payload,
            "updated_at": "",
        }, detail=True)

        if item.get("available") is not True:
            raise ValueError("Saved analysis report is unavailable")

        content = item.get("content") or ""

        return {
            **history_summary(item),
            "content": content[:MAX_REPORT_CHARS],
            "truncated": len(content) > MAX_REPORT_CHARS,
            "originalChars": len(content),
            "source": "SAVED_ANALYSIS_REPORT",
        }