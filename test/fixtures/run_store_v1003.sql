-- SQLite fixture for pinned Smithers 22e35152 run-store migrations 0002 and 0003.
CREATE TABLE flows_migrations (
  migration_id INTEGER PRIMARY KEY, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, name TEXT NOT NULL
);
INSERT INTO flows_migrations (migration_id, name) VALUES
  (1001, 'run-store_initial'), (1002, 'run-store_lineage'), (1003, 'run-store_execution_revisions');

ALTER TABLE flows_runs ADD COLUMN lineage_id TEXT CHECK (lineage_id IS NULL OR length(lineage_id) > 0);
ALTER TABLE flows_runs ADD COLUMN round_ordinal INTEGER CHECK (round_ordinal IS NULL OR
  (typeof(round_ordinal) = 'integer' AND round_ordinal BETWEEN 0 AND 9007199254740991));
CREATE UNIQUE INDEX flows_runs_lineage_idx ON flows_runs (lineage_id, round_ordinal);

CREATE TABLE flows_run_source (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  source TEXT NOT NULL CHECK (length(source) = 32 AND source NOT GLOB '*[^0-9a-f]*'),
  revision INTEGER NOT NULL CHECK (typeof(revision) = 'integer' AND revision BETWEEN 0 AND 9007199254740991)
);
INSERT INTO flows_run_source VALUES (1, lower(hex(randomblob(16))), 0);
CREATE TABLE flows_run_changes (
  run_id TEXT PRIMARY KEY NOT NULL CHECK (length(run_id) > 0),
  revision INTEGER NOT NULL UNIQUE CHECK (typeof(revision) = 'integer' AND revision BETWEEN 1 AND 9007199254740991),
  deleted INTEGER NOT NULL CHECK (deleted IN (0, 1))
);
ALTER TABLE flows_runs ADD COLUMN cancel_acknowledgement_json TEXT
  CHECK (cancel_acknowledgement_json IS NULL OR json_valid(cancel_acknowledgement_json));
INSERT INTO flows_run_changes (run_id, revision, deleted)
  SELECT run_id, ROW_NUMBER() OVER (ORDER BY created_at_ms, run_id), 0 FROM flows_runs;
UPDATE flows_run_source SET revision = (SELECT COUNT(*) FROM flows_run_changes);

CREATE TRIGGER flows_runs_revision_insert AFTER INSERT ON flows_runs BEGIN
  SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM flows_run_source WHERE singleton = 1)
              THEN RAISE(ABORT, 'execution source identity is missing') END;
  UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
  INSERT INTO flows_run_changes (run_id, revision, deleted)
    SELECT NEW.run_id, revision, 0 FROM flows_run_source WHERE singleton = 1
    ON CONFLICT (run_id) DO UPDATE SET revision = excluded.revision, deleted = excluded.deleted;
END;
CREATE TRIGGER flows_runs_revision_update AFTER UPDATE ON flows_runs BEGIN
  SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM flows_run_source WHERE singleton = 1)
              THEN RAISE(ABORT, 'execution source identity is missing') END;
  UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
  INSERT INTO flows_run_changes (run_id, revision, deleted)
    SELECT NEW.run_id, revision, 0 FROM flows_run_source WHERE singleton = 1
    ON CONFLICT (run_id) DO UPDATE SET revision = excluded.revision, deleted = excluded.deleted;
END;
CREATE TRIGGER flows_runs_revision_delete AFTER DELETE ON flows_runs BEGIN
  SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM flows_run_source WHERE singleton = 1)
              THEN RAISE(ABORT, 'execution source identity is missing') END;
  UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
  INSERT INTO flows_run_changes (run_id, revision, deleted)
    SELECT OLD.run_id, revision, 1 FROM flows_run_source WHERE singleton = 1
    ON CONFLICT (run_id) DO UPDATE SET revision = excluded.revision, deleted = excluded.deleted;
END;
CREATE TRIGGER flows_runs_identity_immutable BEFORE UPDATE OF run_id ON flows_runs
  WHEN NEW.run_id <> OLD.run_id
  BEGIN SELECT RAISE(ABORT, 'run identity is immutable'); END;
