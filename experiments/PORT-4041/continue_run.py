#!/usr/bin/env python3
"""Continue an edited Blood workflow from work that earlier runs already finished.

An unmodified smithers-blood executable does all execution, leasing, admission and
settlement. This planner reads the engine database, decides which recorded results
still answer the edited definition, seeds them through the public CLI, and lets the
engine run the rest. See README.md beside this file for the reuse rule.
"""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time

PURE = {"system/input", "system/succeed", "system/fail"}
TERMINAL = {"completed", "failed", "cancelled"}
SEED, PARTIAL_SEED = "blood-continue", "blood-continue-partial"
MISSING = object()


class Refused(Exception):
    def __init__(self, code, **detail):
        super().__init__(code)
        self.report = {"error": code, **detail}


def plain(value):
    """1 and 1.0 are the same JSON number to the engine."""
    if isinstance(value, float) and value.is_integer() and abs(value) < 1 << 53:
        return int(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    return [plain(v) for v in value] if isinstance(value, list) else value


def canon(value):
    return json.dumps(plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def attempt_digest(run, action, step, tier):
    """The engine's own step key (attempt_key in workflow.blood), checked in test_continue.py."""
    def frame(prefix, text):
        return f"{prefix}{len(text.encode('utf-16-le')) // 2}:{text}"
    scope = frame("action/", action) + frame("/g:", step)
    return sha("key1_" + sha(canon({"kind": "invocation", "runId": run, "parentScope": scope, "ordinal": 1, "tier": tier})))


def project(value, path):
    """Mirror of project_result: own JSON properties, array indices and array length."""
    for position, key in enumerate(path):
        if isinstance(value, dict):
            if key not in value:
                return MISSING
            value = value[key]
        elif isinstance(value, list):
            if key == "length":
                return len(value) if position + 1 == len(path) else MISSING
            if not (key.isascii() and key.isdigit()) or (len(key) > 1 and key[0] == "0") or int(key) >= len(value):
                return MISSING
            value = value[int(key)]
        else:
            return MISSING
    return value


def resolved_input(step, values):
    base = json.loads(json.dumps(step.get("input")))
    reference = step.get("inputFrom")
    if reference:
        return project(values.get(reference["from"], MISSING), reference.get("path", []))
    for binding in step.get("inputBindings") or []:
        value = project(values.get(binding["from"], MISSING), binding.get("path", []))
        if value is MISSING:
            return MISSING
        if not binding["at"]:
            return MISSING
        target = base
        for key in binding["at"][:-1]:
            target = target[int(key)] if isinstance(target, list) else target[key]
        last = binding["at"][-1]
        target[int(last) if isinstance(target, list) else last] = value
    return base


def topological(definition):
    steps = {s["node"]["id"]: s for s in definition["steps"]}
    if len(steps) != len(definition["steps"]):
        raise Refused("invalid_definition")
    waiting = {name: len(s["node"]["dependsOn"]) for name, s in steps.items()}
    users = {name: [] for name in steps}
    for name, step in steps.items():
        for dep in step["node"]["dependsOn"]:
            if dep not in steps:
                raise Refused("invalid_definition")
            users[dep].append(name)
    order = [name for name in steps if waiting[name] == 0]
    for name in order:
        for user in users[name]:
            waiting[user] -= 1
            if waiting[user] == 0:
                order.append(user)
    if len(order) != len(steps):
        raise Refused("invalid_definition")
    return steps, order


def content(step, action_input, deps):
    """Everything a compiled handler receives except its run ID and attempt number."""
    return canon({"step": step["node"]["id"], "action": step["action"], "input": action_input,
                  "deps": deps, "contract": step.get("importedContract")})


def dead_owner(run, host, owner):
    if owner["hostId"] == host:
        try:
            os.kill(owner["pid"], 0)
        except ProcessLookupError:
            return {"expectedOwner": owner, "checkedAtMs": int(time.time() * 1000), "kind": "same-host-pid-dead"}
        except PermissionError:
            pass
    raise Refused("busy", runId=run)


class Engine:
    def __init__(self, binary, state, observations):
        self.binary, self.state, self.observations = str(binary), str(state), str(observations)
        self.calls = 0
        self.scratch = tempfile.TemporaryDirectory(prefix="blood-continue-")
        self.sandbox = str(Path(self.scratch.name).resolve() / "keys.sqlite")
        self.call(["database", "migrate", "--state", self.sandbox, "--json"])
        self.keys = {}

    def call(self, args, body=None):
        self.calls += 1
        done = subprocess.run([self.binary, *args], input=b"" if body is None else canon(body).encode(), capture_output=True)
        if done.returncode:
            message = done.stderr.decode(errors="replace").strip()
            try:
                message = json.loads(message)["error"]
            except (ValueError, KeyError, TypeError):
                pass
            raise Refused(message or "engine_failed", command=args[0])
        return json.loads(done.stdout)

    def key(self, definition, payload):
        """Validate a plan and get its engine key without touching the real database."""
        name = canon([definition] if payload is MISSING else [definition, payload])
        if name not in self.keys:
            body = {"runId": f"probe-{len(self.keys)}", "definition": definition}
            if payload is not MISSING:
                body["payload"] = payload
            self.keys[name] = self.call(["workflow-submit", self.sandbox, self.observations], body)["workflowKey"]
        return self.keys[name]

    def reader(self):
        db = sqlite3.connect(f"file:{self.state}?mode=ro", uri=True, timeout=5)
        db.execute("BEGIN")
        return db

    def drive(self, run, host):
        """Drive to a resting state. A watcher may win the claim, in which case wait for it."""
        while True:
            db = self.reader()
            status, owner_host, pid, nonce, beat = db.execute("""SELECT status, owner_host_id, owner_pid, owner_nonce,
                heartbeat_at_ms FROM flows_runs WHERE run_id=?""", (run,)).fetchone()
            db.close()
            body = {"runId": run, "hostId": host}
            try:
                if status == "running":
                    body["evidence"] = dead_owner(run, host, {"hostId": owner_host, "pid": pid, "nonce": nonce})
                return self.call(["workflow-example", self.state, self.observations], body)
            except Refused as refusal:
                if refusal.report["error"] != "busy" or (beat and time.time() * 1000 - beat > 30_000):
                    raise
                time.sleep(0.05)


class Source:
    """The recorded results of one run, with what each step saw when it ran."""

    def __init__(self, db, run, state, status):
        self.run, self.state, self.status = run, state, status
        self.definition = state["definition"]
        self.payload = state["payload"] if "payload" in state else MISSING
        self.steps, self.order = topological(self.definition)
        self.trusted = None
        origins = [run, *state.get("forkKeyRunIds", [])]
        rows = {digest: (kind, outcome) for digest, kind, outcome in db.execute(
            "SELECT step_key_digest, state, outcome_json FROM flows_attempts WHERE run_id=? ORDER BY attempt", (run,))}
        self.values = {o["id"]: o["value"] for o in state.get("result", {}).get("outputs", [])}
        self.irreversible = set()
        self.digests = {}
        for name, step in self.steps.items():
            for tier in ("compensable", "irreversible"):
                for origin in origins:
                    digest = attempt_digest(origin, step["action"], name, tier)
                    if digest not in rows:
                        continue
                    self.digests[name] = digest
                    if tier == "irreversible":
                        self.irreversible.add(name)
                    if rows[digest][0] == "succeeded" and name not in self.values:
                        self.values[name] = json.loads(rows[digest][1])
                    break
        if status not in TERMINAL:
            self.read_events(db)
        # A partial wave seeds bare placeholders for values it only passes along, so
        # those steps say nothing about what their action was asked.
        bare = {digest for (digest,) in db.execute("""SELECT json_extract(payload_json,'$.stepKeyDigest')
            FROM flows_journal_events WHERE run_id=? AND event_type='flows.engine.attempt-started' AND source_id LIKE ?""",
                                                   (run, PARTIAL_SEED + ":%"))}
        self.entries = {}
        for name in self.order:
            if self.digests.get(name) in bare:
                continue
            step = self.steps[name]
            if name not in self.values or step["action"] in PURE:
                continue
            action_input = resolved_input(step, self.values)
            deps = [[d, self.values[d]] for d in step["node"]["dependsOn"] if d in self.values]
            if action_input is not MISSING:
                self.entries[name] = (action_input, deps, content(step, action_input, deps))

    def read_events(self, db):
        for name in self.order:
            step = self.steps[name]
            if step["action"] == "system/wait-for" and "name" in (step.get("input") or {}):
                row = db.execute("""SELECT exit_json FROM flows_deferred_completions WHERE flow_name=? AND execution_id=?
                    AND deferred_name=? AND consumed_at_ms IS NOT NULL""",
                                 (self.definition["name"], self.run, "WaitFor/" + step["input"]["name"])).fetchone()
                exit_ = json.loads(row[0]) if row else {}
                if exit_.get("_tag") == "Success" and "value" in exit_:
                    self.values[name] = exit_["value"]
            elif step["action"] == "system/input" and self.payload is not MISSING:
                self.values[name] = self.payload
            elif step["action"] == "system/succeed":
                value = resolved_input(step, self.values)
                if value is not MISSING:
                    self.values[name] = value

    def matches_host(self, engine):
        """Results bind the action versions they ran under. A host with other versions gets no reuse."""
        if self.trusted is None:
            try:
                self.trusted = engine.key(self.definition, self.payload) == self.state["bloodWorkflow"]
            except Refused:
                self.trusted = False
        return self.trusted


def load(db, run):
    row = db.execute("SELECT state_json, status FROM flows_runs WHERE run_id=?", (run,)).fetchone()
    if row is None:
        raise Refused("run_not_found", runId=run)
    state = json.loads(row[0])
    if "bloodWorkflow" not in state:
        raise Refused("not_a_blood_workflow", runId=run)
    return Source(db, run, state, row[1])


def frame_prefix(db, source, target_steps, target_order):
    """Model of a definition-changing time-travel fork: keep only attempts that finished
    before the first changed step started. Used as a comparison policy, not as the result."""
    changed = set()
    for name in target_order:
        step, old = target_steps[name], source.steps.get(name)
        strip = lambda s: canon({k: v for k, v in s.items() if v not in (None, [])})
        if old is None or strip(step) != strip(old) or changed.intersection(step["node"]["dependsOn"]):
            changed.add(name)
    seen = {}
    for seq, kind, digest in db.execute("""SELECT seq, event_type, json_extract(payload_json,'$.stepKeyDigest') FROM flows_journal_events
            WHERE run_id=? AND event_type IN ('flows.engine.attempt-started','flows.engine.attempt-finished')""", (source.run,)):
        seen[(digest, kind.rsplit("-", 1)[1])] = seq
    names = [n for n in source.steps if n in source.digests]
    cut = min([seen.get((source.digests[n], "started"), 0) for n in names if n in changed] or [1 << 62])
    return {n for n in names if n not in changed and seen.get((source.digests[n], "finished"), 1 << 62) < cut}


def evaluate(engine, target, payload, sources, lineage, policy, allowed, prefix):
    """Decide each step as reuse, run, recheck, pure or skip, in dependency order."""
    steps, order = topological(target)
    memo, near = {}, {}
    for source in sources:
        for name, (action_input, deps, key) in source.entries.items():
            if name not in steps:
                continue
            memo.setdefault(key, (source, name))
            near.setdefault((name, source.steps[name]["action"]), []).append((action_input, deps, source))
    # Same step, or a step that was since renamed or removed: its outside effect may already exist.
    crossed = {}
    for source in lineage:
        for name in source.irreversible:
            action = source.steps[name]["action"]
            for user, step in steps.items():
                if step["action"] == action and (user == name or name not in steps):
                    crossed.setdefault(user, []).append({"runId": source.run, "step": name})
    values, skipped, plan, cascading = {}, set(), {}, set()
    for name in order:
        step, wants = steps[name], steps[name]["node"]["dependsOn"]
        guard, lenient = step.get("when"), step.get("allowSkippedDependencies") is True
        unknown = [d for d in wants if d not in values and d not in skipped]
        action_input = MISSING
        if guard and guard["step"] not in unknown:
            chosen = guard["step"] in values and (canon(values[guard["step"]]) == canon(guard["equals"])) != bool(guard.get("negate"))
            if not chosen:
                skipped.add(name)
                plan[name] = {"decision": "skip"}
                continue
        if not unknown:
            present = [d for d in wants if d in values]
            refs = [r["from"] for r in ([step["inputFrom"]] if step.get("inputFrom") else step.get("inputBindings") or [])]
            if (len(present) < len(wants) and not (lenient and present)) or (lenient and any(r not in values for r in refs)):
                skipped.add(name)
                plan[name] = {"decision": "skip"}
                continue
            action_input = resolved_input(step, values)
        if step["action"] in PURE:
            plan[name] = {"decision": "pure"}
            value = payload if step["action"] == "system/input" else action_input
            if step["action"] != "system/fail" and value is not MISSING and not unknown:
                values[name] = value
            continue
        known = [[d, values[d]] for d in wants if d in values]
        if policy != "scratch" and not unknown and action_input is not MISSING:
            hit = memo.get(content(step, action_input, known))
            if hit and (policy != "frame" or name in prefix) and hit[0].matches_host(engine):
                values[name] = hit[0].values[hit[1]]
                plan[name] = {"decision": "reuse", "from": hit[0].run,
                              "irreversible": hit[1] in hit[0].irreversible}
                continue
        recorded = [e for e in near.get((name, step["action"]), []) if e[2].matches_host(engine)]
        # "content" holds a step back whenever its inputs might still come out unchanged. "eager" expects a
        # step the user did not edit to answer differently once its own inputs moved, so it holds less. Neither guesses about outside effects.
        hopeful = policy == "content" or policy == "eager" and (name in crossed or not cascading.intersection(unknown))
        if hopeful and unknown and any(_could_match(step, e, values, wants, skipped) for e in recorded):
            plan[name] = {"decision": "recheck", "waitingOn": unknown}
            continue
        reason = "never_called" if not near.get((name, step["action"])) else "input_or_dependency_changed" if recorded else "action_version_changed"
        plan[name] = {"decision": "run", "reason": reason}
        if any(asked(step) == asked(e[2].steps[name]) for e in recorded):
            cascading.add(name)
    if policy != "scratch":
        for name, entry in plan.items():
            if entry["decision"] in ("run", "recheck") and name in crossed and name not in allowed:
                entry["alreadyCrossed"] = crossed[name]
    return steps, order, values, skipped, plan


def asked(step):
    return canon([step.get("input"), step.get("inputFrom"), step.get("inputBindings") or []])


def _could_match(step, entry, values, wants, skipped):
    """A recorded call can still answer this step if it agrees with every dependency we already know."""
    recorded = dict(entry[1])
    if [d for d in wants if d not in skipped and d in recorded] != [d for d, _ in entry[1]]:
        return False
    if any(d in values and (d not in recorded or canon(values[d]) != canon(recorded[d])) for d in wants):
        return False
    if any(d in recorded for d in skipped):
        return False
    guessed = resolved_input(step, recorded)
    return guessed is not MISSING and canon(guessed) == canon(entry[0])


def select_wave(steps, order, values, skipped, plan):
    """The next submission. Rechecked steps wait for a real dependency value, everything else goes now."""
    held = set()
    for name in order:
        if plan[name]["decision"] == "recheck" or held.intersection(steps[name]["node"]["dependsOn"]):
            held.add(name)
    if not held:
        return None
    todo = [n for n in order if n not in held and n not in values and n not in skipped]
    keep = set(todo)
    if any(steps[n].get("when") for n in order):
        for name in reversed(order):
            if name in keep:
                keep.update(steps[name]["node"]["dependsOn"])
    else:
        for name in todo:
            keep.update(steps[name]["node"]["dependsOn"])
    return keep


def wave_definition(target, steps, values, plan, keep, conditional):
    out = []
    for authored in target["steps"]:
        name = authored["node"]["id"]
        if keep is not None and name not in keep:
            continue
        step = json.loads(json.dumps(authored))
        known = name in values and plan[name]["decision"] in ("reuse", "pure")
        if known and (keep is not None and not conditional):
            step["node"]["dependsOn"] = []
        if known and (step["action"].startswith("system/") and step["action"] not in PURE
                      or keep is not None and not conditional):
            for field in ("inputFrom", "inputBindings", "importedContract", "retry"):
                step.pop(field, None)
            # Recorded waits, children and races have no attempt to seed, so their value stands in.
            if step["action"].startswith("system/"):
                step["action"], step["input"] = "system/succeed", values[name]
            else:
                step["input"] = None
        out.append(step)
    definition = {"name": target["name"], "steps": out}
    if target.get("concurrency"):
        definition["concurrency"] = target["concurrency"]
    return definition


class Continuation:
    def __init__(self, engine, request, policy):
        self.engine, self.policy = engine, policy
        self.target = request["definition"]
        self.payload = request["payload"] if "payload" in request else MISSING
        self.run, self.host = request["runId"], request["hostId"]
        self.allowed = set(request.get("allowEffects", []))
        self.source_ids, self.history = request["from"], request.get("history", False)
        if not isinstance(self.source_ids, list) or not self.source_ids:
            raise ValueError("from must list at least one run")
        identity = canon([self.target, None if self.payload is MISSING else [self.payload], policy])
        self.prefix = f"{self.run}/{sha(identity)[:12]}/"
        self.seeded = 0

    def waves(self, db):
        rows = db.execute("SELECT run_id, status, state_json FROM flows_runs WHERE run_id > ? AND run_id < ?",
                          (self.prefix, self.prefix[:-1] + "0")).fetchall()
        return sorted(rows, key=lambda row: int(row[0][len(self.prefix):].split(".")[0]))

    def plan(self, db):
        own = [Source(db, run, json.loads(state), status) for run, status, state in self.waves(db)
               if "bloodWorkflow" in json.loads(state)]
        taken, sources, queue = {s.run for s in own}, [*reversed(own)], list(self.source_ids)
        for run in queue:
            if run in taken:
                continue
            taken.add(run)
            # A continuation is named by its request. Its results live in the runs under that name.
            under = [name for (name,) in db.execute("""SELECT run_id FROM flows_runs WHERE run_id > ? AND run_id < ?
                AND json_type(state_json,'$.bloodWorkflow')='text' ORDER BY created_at_ms DESC, run_id DESC""", (run + "/", run + "0"))]
            if under and db.execute("SELECT 1 FROM flows_runs WHERE run_id=?", (run,)).fetchone() is None:
                queue.extend(under)
                continue
            sources.append(load(db, run))
            # An earlier continuation names the runs its seeds came from.
            queue.extend(source.split(":", 1)[1].rsplit(":attempt:", 1)[0] for (source,) in db.execute(
                """SELECT DISTINCT source_id FROM flows_journal_events WHERE run_id=?
                AND event_type='flows.engine.attempt-started' AND source_id LIKE 'blood-continue%'""", (run,)))
        lineage = list(sources)
        if self.history:
            for (run,) in db.execute("""SELECT run_id FROM flows_runs WHERE json_extract(state_json,'$.flowName')=?
                    AND json_type(state_json,'$.bloodWorkflow')='text' ORDER BY created_at_ms DESC, run_id DESC LIMIT 200""",
                                     (self.target["name"],)).fetchall():
                if run not in taken:
                    sources.append(load(db, run))
        if self.policy == "scratch":
            sources = own
        prefix = set()
        if self.policy == "frame":
            steps, order = topological(self.target)
            first = next((s for s in sources if s.run == self.source_ids[0]), None)
            prefix = frame_prefix(db, first, steps, order) if first else set()
        return evaluate(self.engine, self.target, self.payload, sources, lineage, self.policy, self.allowed, prefix)

    def preview(self):
        self.engine.key(self.target, self.payload)
        db = self.engine.reader()
        try:
            _, order, _, _, plan = self.plan(db)
        finally:
            db.close()
        return {"runId": self.run, "steps": [{"id": name, **plan[name]} for name in order]}

    def execute(self):
        self.engine.key(self.target, self.payload)
        # One planner per continuation on this host. The kernel drops the lock if we die.
        with open(self.engine.state + ".continue.lock", "ab") as gate:
            try:
                fcntl.lockf(gate, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, int(sha(self.prefix)[:12], 16))
            except OSError:
                raise Refused("busy", continuation=self.run) from None
            return self.advance()

    def advance(self):
        before = None
        while True:
            # An open read transaction would block the engine's commits, so close it before driving.
            db = self.engine.reader()
            waves = self.waves(db)
            db.close()
            if waves:
                run, status, state = waves[-1]
                state = json.loads(state)
                if status not in TERMINAL and "bloodWorkflow" in state:
                    result = self.engine.drive(run, self.host)
                    if result["status"] != "completed":
                        return self.report(run, result)
                    continue
                if status not in TERMINAL:
                    self.close(run, status)
                if status == "completed" and run.endswith(".final"):
                    return self.report(run, state["result"])
            db = self.engine.reader()
            try:
                steps, order, values, skipped, plan = self.plan(db)
            finally:
                db.close()
            blocked = {n: e["alreadyCrossed"] for n, e in plan.items() if e["decision"] == "run" and "alreadyCrossed" in e}
            if blocked:
                raise Refused("effect_already_crossed", steps=blocked)
            keep = select_wave(steps, order, values, skipped, plan)
            if keep is not None and keep == before:
                raise Refused("no_progress", steps=sorted(keep))
            before = keep
            conditional = any(s.get("when") for s in steps.values())
            definition = wave_definition(self.target, steps, values, plan, keep, conditional)
            number = len(waves)
            run = f"{self.prefix}{number}" + (".final" if keep is None else "")
            seeds = [(s["node"]["id"], s["action"], values[s["node"]["id"]], plan[s["node"]["id"]])
                     for s in definition["steps"] if plan[s["node"]["id"]]["decision"] == "reuse" and not s["action"].startswith("system/")]
            self.publish(run, definition, seeds, SEED if keep is None or conditional else PARTIAL_SEED)
            result = self.engine.drive(run, self.host)
            if result["status"] != "completed" or keep is None:
                return self.report(run, result)

    def publish(self, run, definition, seeds, label):
        """Create the run as an opaque record, seed it, then publish the plan in one transition.

        A watcher only picks up runs that carry a Blood plan, so it cannot start this one early
        and repeat work that is about to be seeded.
        """
        engine, state = self.engine, self.engine.state
        flags = ["--state", state, "--json"]
        plan = {"flowName": definition["name"], "bloodWorkflow": engine.key(definition, self.payload), "definition": definition}
        if self.payload is not MISSING:
            plan["payload"] = self.payload
        if len(canon({"runId": run, "hostId": self.host, "definition": definition, "payload": plan.get("payload")}).encode()) > 2 << 20:
            raise Refused("continuation_too_large")
        owner = {"hostId": self.host, "pid": os.getpid(), "nonce": secrets.token_hex(16)}
        placeholder = {"flowName": definition["name"], "continuation": "preparing"}
        engine.call(["runs", "create", run, *flags], placeholder)
        self.own(run, owner, {"status": "pending", "owner": None, "heartbeatAtMs": None})
        renewed = time.monotonic()
        for name, action, value, entry in seeds:
            tier = "irreversible" if entry["irreversible"] else "compensable"
            digest = attempt_digest(run, action, name, tier)
            if time.monotonic() - renewed > 8:
                engine.call(["runs", "heartbeat", run, *flags], {"owner": owner})
                renewed = time.monotonic()
            where = [run, "--step", digest, "--attempt", "1", *flags]
            admission = {"owner": owner, "sourceId": f"{label}:{entry['from']}", "lineageId": run, "cacheKey": None, "tier": tier}
            started = engine.call(["attempts", "admit", *where], admission)
            if started.get("_tag") != "Started":
                raise Refused("seed_refused", step=name, outcome=started)
            settled = engine.call(["attempts", "settle", *where], {"admission": admission, "outcome": value})
            if settled.get("_tag") != "Settled":
                raise Refused("seed_refused", step=name, outcome=settled)
            self.seeded += 1
        moved = engine.call(["runs", "transition-owned", run, *flags],
                            {"owner": owner, "toStatus": "suspended", "abandonedWait": "released", "stateJson": canon(plan)})
        if moved.get("_tag") != "Transitioned":
            raise Refused("publish_refused", outcome=moved)

    def own(self, run, owner, expected, evidence=None):
        claim = {"claimant": owner, "nowMs": int(time.time() * 1000), "expected": expected}
        if evidence:
            claim["evidence"], claim["nowMs"] = evidence, evidence["checkedAtMs"]
        taken = self.engine.call(["runs", "claim-and-own", run, "--state", self.engine.state, "--json"], claim)
        if taken.get("_tag") != "Activated":
            raise Refused("busy", runId=run, outcome=taken)

    def close(self, run, status):
        """Retire a wave whose planner died while seeding. It never carried a plan, so nothing ran."""
        db = self.engine.reader()
        host, pid, nonce, beat = db.execute("""SELECT owner_host_id, owner_pid, owner_nonce, heartbeat_at_ms
            FROM flows_runs WHERE run_id=?""", (run,)).fetchone()
        db.close()
        held = {"hostId": host, "pid": pid, "nonce": nonce} if status == "running" else None
        owner = {"hostId": self.host, "pid": os.getpid(), "nonce": secrets.token_hex(16)}
        self.own(run, owner, {"status": status, "owner": held, "heartbeatAtMs": beat},
                 dead_owner(run, self.host, held) if held else None)
        self.engine.call(["runs", "transition-owned", run, "--state", self.engine.state, "--json"],
                         {"owner": owner, "toStatus": "failed"})

    def report(self, run, result):
        db = self.engine.reader()
        try:
            waves = self.waves(db)
            ran = [event for wave, _, _ in waves for (event,) in db.execute(
                """SELECT json_extract(payload_json,'$.stepKeyDigest') FROM flows_journal_events WHERE run_id=?
                AND event_type='flows.engine.attempt-started' AND source_id LIKE 'blood-workflow:%'""", (wave,))]
        finally:
            db.close()
        reply = {"continuation": self.run, "runId": run, "waves": len(waves), "executed": len(ran), "seeded": self.seeded}
        reply.update(result)
        return reply


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verb", choices=("plan", "run"))
    parser.add_argument("binary")
    parser.add_argument("state")
    parser.add_argument("observations")
    parser.add_argument("--policy", choices=("content", "eager", "frame", "scratch"), default="eager")
    options = parser.parse_args()
    began = time.monotonic()
    try:
        request = json.loads(sys.stdin.read())
        unknown = set(request) - {"runId", "hostId", "definition", "payload", "from", "history", "allowEffects"}
        if unknown:
            raise Refused("invalid_input", fields=sorted(unknown))
        engine = Engine(options.binary, Path(options.state).resolve(strict=True), Path(options.observations).resolve(strict=True))
        work = Continuation(engine, request, options.policy)
        reply = work.preview() if options.verb == "plan" else work.execute()
        reply["engineCalls"], reply["elapsedMs"] = engine.calls, round((time.monotonic() - began) * 1000)
        print(canon(reply))
        return 0 if reply.get("status", "completed") in ("completed", "suspended") else 1
    except (ValueError, KeyError, TypeError, IndexError) as error:
        print(canon({"error": "invalid_input", "detail": f"{type(error).__name__}: {error}"}), file=sys.stderr)
        return 2
    except Refused as refusal:
        print(canon(refusal.report), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
