-- The SQLite completion columns from pinned engine-store migrations 3001 and 3008.
ALTER TABLE flows_runs ADD COLUMN waiting_request TEXT
  CHECK (waiting_request IS NULL OR json_valid(waiting_request));
CREATE TABLE flows_deferred_completions (
  flow_name TEXT NOT NULL CHECK (length(flow_name) > 0),
  execution_id TEXT NOT NULL CHECK (length(execution_id) > 0),
  deferred_name TEXT NOT NULL CHECK (length(deferred_name) > 0),
  exit_json TEXT NOT NULL CHECK (json_valid(exit_json)),
  metadata_json TEXT CHECK (metadata_json IS NULL OR json_valid(metadata_json)),
  completed_at_ms INTEGER NOT NULL CHECK (typeof(completed_at_ms) = 'integer'
    AND completed_at_ms BETWEEN 0 AND 9007199254740991),
  consumed_at_ms INTEGER CHECK (consumed_at_ms IS NULL OR (typeof(consumed_at_ms) = 'integer'
    AND consumed_at_ms BETWEEN 0 AND 9007199254740991)),
  PRIMARY KEY (flow_name, execution_id, deferred_name),
  FOREIGN KEY (execution_id) REFERENCES flows_runs (run_id)
);
CREATE INDEX flows_deferred_completions_unconsumed_idx
  ON flows_deferred_completions (flow_name, execution_id, deferred_name) WHERE consumed_at_ms IS NULL;

CREATE TABLE flows_clock_deadlines (
  flow_name TEXT NOT NULL CHECK (length(flow_name) > 0),
  execution_id TEXT NOT NULL CHECK (length(execution_id) > 0),
  clock_name TEXT NOT NULL CHECK (length(clock_name) > 0),
  deferred_name TEXT NOT NULL CHECK (length(deferred_name) > 0),
  due_at_ms INTEGER NOT NULL CHECK (typeof(due_at_ms) = 'integer' AND due_at_ms BETWEEN 0 AND 9007199254740991),
  completed_at_ms INTEGER CHECK (completed_at_ms IS NULL OR (typeof(completed_at_ms) = 'integer'
    AND completed_at_ms BETWEEN 0 AND 9007199254740991)),
  PRIMARY KEY (flow_name, execution_id, clock_name),
  FOREIGN KEY (execution_id) REFERENCES flows_runs (run_id)
);
CREATE INDEX flows_clock_deadlines_pending_idx ON flows_clock_deadlines (completed_at_ms, due_at_ms);
