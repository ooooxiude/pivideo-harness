"""Optional paid Pi/Harness smoke test using an existing parsed video.

Run from server-python with: python -m scripts.pi_live_smoke --live
Only a uniquely named temporary goal is written; its checkpoints are removed.
"""

import argparse
import os
from uuid import uuid4

from app.agent_budget import AgentBudget
from app.analysis_checkpoints import AnalysisCheckpoints
from app.analysis_submit import goal_digest
from app.database import MysqlMediaRepository
from app.pi_agent import PiAgentClient, PiCapabilityService
from app.session import RedisSessionStore
from app.video_agent_harness import VideoAgentHarness


class MemoryTrace:
    def __init__(self):
        self.snapshot = {"counters": {}, "estimatedCost": 0.0}

    def increment(self, metric, amount=1):
        counters = self.snapshot["counters"]
        counters[metric] = counters.get(metric, 0) + amount


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="allow a paid DeepSeek call")
    parser.add_argument("--media-id", type=int, help="existing media with a parsed context")
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=1, help="Pi critic rounds")
    args = parser.parse_args()
    if not args.live:
        parser.error("pass --live to run the paid model smoke test")

    repository, store = MysqlMediaRepository(), RedisSessionStore()
    try:
        cursor = repository.connection.cursor()
        try:
            if args.media_id is None:
                cursor.execute("SELECT id FROM media_files ORDER BY id LIMIT 1")
                row = cursor.fetchone()
                media_id = row[0] if row else None
            else:
                media_id = args.media_id
        finally:
            cursor.close()
        if media_id is None:
            raise RuntimeError("No media is available for the live smoke test")
        media = repository.get_by_id(media_id)
        if media is None:
            raise RuntimeError("Media does not exist")
        checkpoints = AnalysisCheckpoints(repository, store.client)
        context = checkpoints.load_context(media_id)
        if context is None or not context["segments"]:
            raise RuntimeError("Media has no parsed video evidence")

        goal = "Pi 迁移验证：用一句话概括视频内容并引用原始证据。" + uuid4().hex
        digest = goal_digest(goal, "GENERAL")
        key = f"agent:checkpoint:{media_id}:goal:{digest}"
        trace = MemoryTrace()
        previous_rounds = os.environ.get("AGENT_MAX_ROUNDS")
        os.environ["AGENT_MAX_ROUNDS"] = str(args.rounds)
        try:
            with AgentBudget(trace):
                state = VideoAgentHarness(checkpoints, PiAgentClient, PiCapabilityService).run(
                    {**context, "userGoal": goal}, media_id, media["user_id"], "GENERAL", trace)
            print("live_smoke=passed", "round=" + str(state["round"]),
                  "tool_calls=" + str(trace.snapshot["counters"].get("piToolCalls", 0)),
                  "critic_passed=" + str(state["critique"]["passed"]),
                  "unsupported_claims=" + str(len(state["critique"]["unsupportedClaims"])))
        finally:
            if previous_rounds is None:
                os.environ.pop("AGENT_MAX_ROUNDS", None)
            else:
                os.environ["AGENT_MAX_ROUNDS"] = previous_rounds
            for field in ("plan", "criticState", "result", "stage"):
                repository.delete_checkpoint(media_id, f"goal:{digest}:{field}")
            store.client.delete(key)
            store.client.srem(f"agent:checkpoint:{media_id}:goals", key)
    finally:
        store.close()
        repository.close()


if __name__ == "__main__":
    main()
