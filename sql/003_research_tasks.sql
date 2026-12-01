CREATE TABLE IF NOT EXISTS research_tasks (
    task_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    media_id BIGINT NOT NULL,
    goal_digest CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    status VARCHAR(24) NOT NULL,
    attempt INT UNSIGNED NOT NULL DEFAULT 0,
    agent_run_id CHAR(36) NULL,
    reason VARCHAR(128) NULL,
    created_at DATETIME(3) NOT NULL,
    started_at DATETIME(3) NULL,
    last_heartbeat_at DATETIME(3) NULL,
    lease_expires_at DATETIME(3) NOT NULL,
    stop_requested_at DATETIME(3) NULL,
    finished_at DATETIME(3) NULL,
    active_slot TINYINT GENERATED ALWAYS AS (
      CASE WHEN status IN ('QUEUED','RUNNING','STOP_REQUESTED') THEN 1 ELSE NULL END
    ) STORED,
    UNIQUE KEY uq_research_active (media_id, goal_digest, active_slot),
    KEY idx_research_owner (user_id, media_id, created_at),
    KEY idx_research_lease (status, lease_expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
