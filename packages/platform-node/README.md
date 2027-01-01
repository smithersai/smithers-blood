# Node host

`platform-node` takes its process and standard I/O effects from its caller. It can run a Node entry point with an explicit working directory, arguments, environment and timeout. The [Bun adapter](../platform-bun) uses the same streaming process runner.

## Check a recorded owner

Use `is_alive` for the default [Smithers host policy](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows/platform-node/src/HostLiveness.ts). For two engines sharing one process, use `same_host_pid_probe`. Both calls take `std.sys.Process`. This example checks the current process with a changed nonce.

```blood
let pid = std.sys.Process.pid().to_u64()
let prior = platform_node.Owner { host_id: "worker-a", pid, nonce: .Some("old") }
let current = platform_node.Owner { host_id: "worker-a", pid, nonce: .Some("new") }
let options = platform_node.Liveness { host_id: "worker-a" }
assert !platform_node.is_alive(options, prior, .Some(current.clone()))
assert platform_node.same_host_pid_probe(prior, current)
```

| Observation | Default | Shared process |
| --- | --- | --- |
| Different host | Keep alive | Leave expiry to the lease store |
| Same local PID and different known nonces | Allow reclaim | Probe |
| Same local PID with either nonce missing | Probe | Probe |
| Another local PID | Probe | Probe |
| Local PID zero or above the platform limit | Keep alive | Keep alive |

`Liveness.cross_host_lease` and `Liveness.probe_same_pid` select these behaviors independently. The shared-process helper takes the host from the claimant. Neither policy probes a foreign PID. Blood represents PIDs with `u64` and accepts only 1 through `std.sys.PID_MAX` for signal zero. This upper bound is stricter than the TypeScript limit of a safe JavaScript integer.

For an injected equivalent of the TypeScript `signal` option, provide `platform_node.SignalZero` and call `is_alive_with`. The observer receives a PID only when the policy calls for a probe. Only `.Missing` (the native `ESRCH` response) releases a probed PID. Permission errors, unknown responses and a live process all preserve ownership.

These checks answer a liveness question. A store still checks the lease and the original owner before transferring a run. [Local SQLite recovery](../flows/README.md#recover-a-worker-that-exited-mid-action) additionally requires a stale heartbeat and refuses to reclaim a foreign or reused PID.

## Verify

From the workspace root, use Python 3.10 or later for the [external consumer](test/consumer.py). It builds with only standard I/O and compares 4,320 decisions and the exact sequence of PIDs passed to the observer. The native tests also check this process and an exited child.

```sh
blood test --guard --engine native packages/platform-node
python3 -B packages/platform-node/test/consumer.py
```

For the original implementation, supply the unmodified `HostLiveness.ts` at revision `ab9230be5` and an installed `node_modules` containing Effect 4.1.1. The check verifies the source digest and Effect version, then runs Bun with installs and dotenv loading disabled.

```sh
python3 -B packages/platform-node/test/consumer.py --reference \
  "$SMITHERS/packages/smithers/flows/platform-node/src/HostLiveness.ts" "$NODE_MODULES"
```
