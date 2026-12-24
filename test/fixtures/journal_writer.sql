-- Tables used by durable journal writes from migrations 1, 2, 4 and 6.
CREATE TABLE flows_journal_events (
  run_id TEXT NOT NULL, seq INTEGER NOT NULL, event_id TEXT NOT NULL UNIQUE,
  source_id TEXT NOT NULL, source_seq INTEGER NOT NULL, emitted_at_ms INTEGER NOT NULL,
  event_type TEXT NOT NULL, payload_json TEXT NOT NULL, meta_json TEXT NOT NULL,
  PRIMARY KEY (run_id, seq), UNIQUE (run_id, source_id, source_seq)
);
CREATE INDEX flows_journal_events_run_event_type_idx ON flows_journal_events (run_id, event_type, seq);
CREATE TABLE flows_journal_dedup (
  run_id TEXT NOT NULL, source_id TEXT NOT NULL, source_seq INTEGER NOT NULL,
  event_id TEXT NOT NULL UNIQUE, seq INTEGER NOT NULL, content_hash TEXT NOT NULL,
  PRIMARY KEY (run_id, source_id, source_seq)
);
CREATE TRIGGER flows_journal_dedup_insert_guard BEFORE INSERT ON flows_journal_events
  WHEN EXISTS (SELECT 1 FROM flows_journal_dedup WHERE event_id = NEW.event_id OR
    (run_id = NEW.run_id AND source_id = NEW.source_id AND source_seq = NEW.source_seq))
  BEGIN SELECT RAISE(IGNORE); END;
CREATE TABLE flows_journal_checkpoints (
  run_id TEXT NOT NULL, seq INTEGER NOT NULL, state_json TEXT NOT NULL,
  created_at_ms INTEGER NOT NULL, compacted_at_ms INTEGER, PRIMARY KEY (run_id, seq)
);
INSERT INTO flows_migrations (migration_id, name) VALUES
  (1, 'journal_initial'), (2, 'journal_checkpoints'), (4, 'journal_dedup');
