-- SQLite table and ledger entry from journal migration 0006_consensus.ts.
CREATE TABLE flows_consensus_leases (
  run_id TEXT PRIMARY KEY CHECK (length(run_id) > 0),
  owner_host_id TEXT,
  owner_pid INTEGER CHECK (owner_pid IS NULL OR (typeof(owner_pid) = 'integer' AND owner_pid >= 0)),
  owner_nonce TEXT,
  granted_at_ms INTEGER CHECK (granted_at_ms IS NULL OR (typeof(granted_at_ms) = 'integer' AND granted_at_ms >= 0)),
  heartbeat_at_ms INTEGER CHECK (heartbeat_at_ms IS NULL OR (typeof(heartbeat_at_ms) = 'integer' AND heartbeat_at_ms >= 0)),
  claim_host_id TEXT,
  claim_pid INTEGER CHECK (claim_pid IS NULL OR (typeof(claim_pid) = 'integer' AND claim_pid >= 0)),
  claim_nonce TEXT,
  claimed_at_ms INTEGER CHECK (claimed_at_ms IS NULL OR (typeof(claimed_at_ms) = 'integer' AND claimed_at_ms >= 0))
);
INSERT INTO flows_migrations (migration_id, name) VALUES (6, 'journal_consensus');
