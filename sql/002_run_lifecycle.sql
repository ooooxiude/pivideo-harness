-- MySQL 8.0; run once, with Pi Agent and FastAPI stopped.
-- Existing historical rows are preserved. NULL means a pre-heartbeat run.
ALTER TABLE agent_runs
  ADD COLUMN last_heartbeat_at DATETIME(3) NULL,
  ADD COLUMN lease_expires_at DATETIME(3) NULL,
  ADD INDEX idx_agent_runs_lease (status, lease_expires_at, started_at);
