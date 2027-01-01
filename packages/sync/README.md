# Sync

Run `blood test --engine native` in this directory with Blood 0.0.30 on macOS or Linux. Tests use in-memory data and no host capabilities.

Create a client with `sync.subscribe` and provide a `Projection` to `sync.receive`. Validate the full frame before applying entries. On an application failure, replay the same frame to resume after the committed prefix. A generation change requires a fresh client at the new archive boundary. For delivery without applying entries use `Projection.Observe` and pass `false` for apply. The tests demonstrate the difference between delivered and applied positions.

This ports the subscription cursor rules, bounded run catalog and UTF-16 change/rebase algorithms. The catalog exposes the sliding change window to callers. The code does not open a transport, run a polling worker or implement the Yjs binary protocol, persistent branch storage, presence or sharing. The server and authentication layer remain external.
