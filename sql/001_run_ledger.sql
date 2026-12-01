CREATE TABLE IF NOT EXISTS agent_runs (
  run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
  user_id BIGINT NOT NULL,
  media_id BIGINT NOT NULL,
  execution_mode VARCHAR(16) NOT NULL,
  task_type VARCHAR(32) NOT NULL,
  skill VARCHAR(32) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'RUNNING',
  reason VARCHAR(64) NULL,
  critic_passed BOOLEAN NULL,
  started_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  finished_at DATETIME(3) NULL,
  summary JSON NULL,
  finish_hash CHAR(64) CHARACTER SET ascii NULL,
  INDEX idx_agent_runs_owner (user_id, media_id, started_at),
  INDEX idx_agent_runs_status (status, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS agent_tool_receipts (
  receipt_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
  run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  sequence_no INT NOT NULL,
  stage VARCHAR(16) NOT NULL,
  tool_name VARCHAR(64) NOT NULL,
  status VARCHAR(16) NOT NULL,
  source VARCHAR(16) NOT NULL,
  input_hash CHAR(64) CHARACTER SET ascii NULL,
  output_hash CHAR(64) CHARACTER SET ascii NULL,
  started_at DATETIME(3) NOT NULL,
  duration_ms BIGINT NOT NULL,
  budget_used INT NOT NULL,
  charged BOOLEAN NOT NULL,
  evidence_count INT NULL,
  reason VARCHAR(64) NULL,
  UNIQUE KEY uq_run_sequence (run_id, sequence_no),
  CONSTRAINT fk_receipt_run FOREIGN KEY (run_id) REFERENCES agent_runs(run_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
