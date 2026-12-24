-- SQLite shape from pinned step-cache migrations 0001 and 0002.
CREATE TABLE flows_step_cache (
  key_digest TEXT PRIMARY KEY CHECK (length(key_digest) > 0),
  result_json TEXT NOT NULL CHECK (json_valid(result_json)),
  meta_json TEXT NOT NULL CHECK (json_valid(meta_json)),
  created_at_ms INTEGER NOT NULL CHECK (typeof(created_at_ms) = 'integer' AND created_at_ms BETWEEN 0 AND 9007199254740991),
  recorded_run_id TEXT NOT NULL CHECK (length(recorded_run_id) > 0),
  recorded_event_seq INTEGER NOT NULL CHECK (typeof(recorded_event_seq) = 'integer' AND recorded_event_seq BETWEEN 0 AND 9007199254740991)
);
CREATE TABLE flows_step_cache_recorded (
  key_digest TEXT NOT NULL CHECK (length(key_digest) > 0),
  result_json TEXT NOT NULL CHECK (json_valid(result_json)),
  meta_json TEXT NOT NULL CHECK (json_valid(meta_json)),
  created_at_ms INTEGER NOT NULL CHECK (typeof(created_at_ms) = 'integer' AND created_at_ms BETWEEN 0 AND 9007199254740991),
  recorded_run_id TEXT NOT NULL CHECK (length(recorded_run_id) > 0),
  recorded_event_seq INTEGER NOT NULL CHECK (typeof(recorded_event_seq) = 'integer' AND recorded_event_seq BETWEEN 0 AND 9007199254740991),
  PRIMARY KEY (key_digest, recorded_run_id, recorded_event_seq)
);
CREATE INDEX flows_step_cache_created_at_idx ON flows_step_cache (created_at_ms);
