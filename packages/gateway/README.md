# gateway

Read, follow and diagnose a Smithers run, or route a decision to Control. This is the in-process Blood port of the projection and approval paths in `@smthrs/gateway` at `ab9230be5`. Add `Dep { name: "gateway" }`. The package declares no host capabilities.

## Read a transcript

```blood
namespace gateway_example;

pub fn transcript() -> smithers.gateway.Snapshot fails { std.json.Bad, smithers.gateway.GatewayError } {
    let history = std.json.decode<smithers.gateway.History>(r#"{
        "run":{"runId":"r","flowId":"demo","status":"running","createdAt":1,"updatedAt":5},
        "events":[{"sequence":2,"kind":"control.agent.turn-opened","occurredAt":3,
                   "runId":"r","payload":{"seat":"review"}}]
    }"#)?
    let request = smithers.gateway.Request { selector: .Transcript { run_id: "r" } }
    provide { smithers.gateway.Reader.Memory([move history]), smithers.gateway.Projections.Local(30000) } {
        smithers.gateway.Projections.snapshot(request, 5)?
    }
}
```

`Reader.Memory` takes complete histories in newest-run-first order. A host can supply `Reader` directly or install `Reader.Control` over `smithers.control.ControlRuns` and `smithers.gateway.ControlFeed`. The feed supplies visible summaries and already expanded Control events in journal order. The adapter retries a changing summary up to eight times. The host must authorize each read and supply a coherent partition. The consumer never needs to open the journal.

| Selector | Rows |
| --- | --- |
| `.WorkspaceRuns` | Visible runs, optionally filtered by flow |
| `.RunSummary` | Lifecycle, execution provenance, status rollup and diagnosis |
| `.RunEvents` | Control events, including multiple observations at one sequence |
| `.Transcript` | Agent turns, messages and calls |
| `.RunTree` | Call nodes and their settlement state |
| `.NodeOutput` | Settlement output for one call node |
| `.Approvals` | Run or workspace inbox, including human questions |
| `.FlowDurations` | Per-action sample counts and nearest-rank p50 and p90 durations |

`Snapshot.rows` and the frame payloads use JSON values so the same stream can carry all eight row shapes. The public folds, including `transcript`, `run_tree`, `approvals` and `run_summary`, return typed rows. `digest(events, .Some(run_id))` and `render(subject, digest)` produce counters and a plain text report. Native facts replace legacy echoes in place. A child verdict cannot overwrite the root verdict. `committed_result` requires a matching engine binding and rejects conflicting results.

## Follow and resume

`Projections.subscribe(request, now_ms)` returns a `Started` with initial `frames` and a live `subscription`. Apply complete snapshot brackets atomically. Keep the last applied cursor alongside your local view. Supply the exact selector and that cursor as `Request.after` to resume after a restart.

```blood
namespace gateway_example;

pub fn resume(cursor: smithers.gateway.ProjectionCursor, now_ms: u64) -> smithers.gateway.Started
    needs { smithers.gateway.Projections } fails { smithers.gateway.GatewayError } {
    let request = smithers.gateway.Request { selector: cursor.selector.clone(), after: .Some(cursor.clone()) }
    smithers.gateway.Projections.subscribe(request, now_ms)?
}
```

- Call `Projections.poll(mut started.subscription, now_ms)` when the feed changes or the heartbeat is due. The host provides monotonic millisecond readings and owns scheduling. Poll again to drain a backlog. Each pull processes up to 256 new events and limits row payloads to 4 MiB.
- Append run events and transcript deltas. A native correction to an earlier transcript entry triggers a replacement snapshot. Other deltas replace the entire current result, including an empty list. Idle polls can return a `Heartbeat`.
- Run cursors bind the selector, projection and run to a sequence and zero-based offset. Resuming a subscription checks the exact position in the current partition. A live subscription also checks its retained prefix before advancing. A failed poll preserves the cursor. Cursors are positions, never authorization.
- Only `.RunEvents` accepts `after` for a paged snapshot. Repeat until the result has no rows. Workspace selectors have no shared journal cursor. Polling emits one consolidated workspace update when the view changes. `.FlowDurations` completes after its initial snapshot.

## Decide or answer

Use a row's original `ApprovalPayload`. It carries the target, scope and idempotency key. A normal decision uses `payload.decide(.Approve)` or `payload.decide(.Deny)`. A `WaitFor/` target needs a JSON answer.

```blood
namespace gateway_example;

pub fn answer(payload: smithers.gateway.ApprovalPayload, value: std.json.Value)
    -> smithers.gateway.SubmitApprovalOutput
    needs { smithers.gateway.ControlPrincipal, smithers.gateway.ApprovalControl }
    fails { smithers.gateway.ControlError } {
    smithers.gateway.submit_approval(payload.decide(.Approve, .Some(value.clone())))?
}
```

The host supplies a trusted `ControlPrincipal` and an `ApprovalControl` with `approve`, `deny` and `signal`. Anonymous loopback requests fail before reaching that service. A question's full name, including the attempt suffix, must match its target. An omitted answer is rejected. JSON `null` is an explicit answer. The host receives the original target and authenticated principal, enforces authorization, expiry and durable idempotency, and returns its own receipt. The gateway never treats a conflict or a terminal result as an accepted decision.

## Boundaries

This package contains no server, socket, credentials, background timer, runtime bridge or durable queue. It reads existing Control summaries and event-derived execution evidence. It omits the optional steering and external execution view extensions. Only matching journal evidence earns `events` provenance for a human question. Missing, stale or inconsistent evidence cannot elevate a question.

The host should bound reads before materializing a history. Paged event reads allow up to 100,000 scanned events and 1,000 returned events per page. Other folds and subscriptions require at most 10,000 retained events and 4 MiB per run. Oversized events can be clipped or marked truncated. If a partition still exceeds the budget, the gateway returns `resource_limit`. It does not persist a compacted diagnosis index. Workspace projections inspect up to 500 runs and durations sample up to 20 terminal runs per flow. Times, sequence numbers and attempts use nonnegative integral values. Approval envelopes reject unknown fields.

## Verify

The comparison stages a separate Blood workspace rooted at `gateway`. The [workspace helper](../../test/consumer_workspace.py) follows the compiler graph through the engine store to its artifact dependency.

From the workspace root, use Blood 0.0.30 and a trusted Smithers checkout containing `ab9230be5`. The offline comparison also needs Bun, Effect 4.1.1 and matching installed Smithers dependencies in `node_modules`.

```sh
blood lint packages/gateway/src
blood test --guard --engine native --all-reaching --all-errors packages/gateway/src
python3 packages/gateway/test/reference.py "$SMITHERS" "$SMITHERS/node_modules"
```

The comparison builds a separate consumer with only the gateway dependency, compiles these examples and executes all three. It compares projections, resumed frames, errors, diagnosis text, committed results and approval routes against the pinned TypeScript. It extracts the original approval handler body and supplies recording ports. No listener starts and no approval leaves the process.
