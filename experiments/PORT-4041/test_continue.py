#!/usr/bin/env python3
"""Check continue_run.py against a real smithers-blood executable.

usage: test_continue.py SMITHERS_BLOOD [--cases N] [--seed N] [--other-host BINARY]

Every expected output comes from the engine running the edited workflow from scratch.
--other-host names a build whose action versions differ, for the version control.
"""

import argparse
import contextlib
import copy
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import continue_run as tool  # noqa: E402

SCRIPT = Path(tool.__file__).resolve()


def step(name, action, after=(), value=None, **fields):
    return {"node": {"id": name, "kind": "step", "dependsOn": list(after), "priority": 0}, "action": action, "input": value, **fields}


class Lab:
    def __init__(self, binary, root):
        self.binary, self.root = str(binary), Path(root).resolve()
        self.db, self.seen = self.root / "state.sqlite", self.root / "observations"
        self.seen.mkdir()
        self.call(["database", "migrate", "--state", self.db, "--json", "--time-travel"])

    def call(self, args, body=None, binary=None):
        done = subprocess.run([binary or self.binary, *map(str, args)], input=json.dumps(body).encode() if body is not None else b"",
                              capture_output=True, timeout=60)
        assert done.returncode == 0, done
        return json.loads(done.stdout)

    def drive(self, run, definition=None, **extra):
        body = {"runId": run, "hostId": "lab", **extra}
        if definition is not None:
            body["definition"] = definition
        return self.call(["workflow-example", self.db, self.seen], body)

    def advance(self, request, policy="content", binary=None):
        engine = tool.Engine(binary or self.binary, self.db, self.seen)
        return tool.Continuation(engine, {"hostId": "lab", **request}, policy).execute()

    def refuse(self, code, request, **options):
        try:
            reply = self.advance(request, **options)
        except tool.Refused as refusal:
            assert refusal.report["error"] == code, refusal.report
            return refusal.report
        raise AssertionError(f"expected {code}, got {reply}")

    def sql(self, text, *args):
        with contextlib.closing(sqlite3.connect(self.db, timeout=10)) as db:
            return db.execute(text, args).fetchall()

    def invocations(self, prefix):
        """Handler calls the engine itself journaled, excluding seeded receipts."""
        return self.sql("""SELECT count(*) FROM flows_journal_events WHERE run_id GLOB ? AND source_id LIKE 'blood-workflow:%'
            AND event_type='flows.engine.attempt-started'""", prefix)[0][0]


def shape(result):
    return result["status"], {o["id"]: o["value"] for o in result["outputs"]}, sorted(result.get("skippedSteps", []))


# --- randomized differential check ---------------------------------------------------------

def random_step(rng, name, earlier):
    after = rng.sample(earlier, rng.randint(0, min(3, len(earlier)))) if earlier else []
    kind = rng.choice(["count-lines", "echo-input", "echo-input", "summarize", "summarize", "system/succeed"])
    if kind == "count-lines":
        # Several texts share a line count, so edits often leave the result unchanged.
        return step(name, kind, after, rng.choice(["a", "b", "a\nb", "c\nd", "x\ny\nz"]))
    if kind == "summarize":
        return step(name, kind, after)
    made = step(name, kind, after, rng.choice([1, "s", {"k": [None, 2]}, {"z": 1, "a": None}]))
    if after and rng.random() < 0.5:
        if rng.random() < 0.5:
            made.update(input=None, inputFrom={"from": rng.choice(after), "path": []})
        else:
            made.update(input={"slot": [None, "keep"]}, inputBindings=[{"at": ["slot", "0"], "from": rng.choice(after), "path": []}])
    return made


def random_flow(rng):
    steps, names = [], [f"s{i}" for i in range(rng.randint(2, 9))]
    branching = rng.random() < 0.3
    for index, name in enumerate(names):
        made = random_step(rng, name, names[:index])
        wants = made["node"]["dependsOn"]
        if branching and wants and rng.random() < 0.4:
            made["when"] = {"step": rng.choice(wants), "equals": rng.choice([1, 2, "s"]), "negate": rng.random() < 0.5}
        if branching and wants and rng.random() < 0.5:
            made["allowSkippedDependencies"] = True
        steps.append(made)
    flow = {"name": "Fuzz", "steps": steps}
    if rng.random() < 0.6:
        flow["concurrency"] = {"steps": rng.randint(2, 4)}
    return flow


def edited(rng, flow):
    flow = copy.deepcopy(flow)
    for _ in range(rng.randint(1, 2)):
        steps = flow["steps"]
        names = [s["node"]["id"] for s in steps]
        at = rng.randrange(len(steps))
        move = rng.choice(["swap", "swap", "reword", "reword", "retype", "insert", "drop", "concurrency", "reverse"])
        if move == "swap":
            steps[at] = random_step(rng, names[at], names[:at])
        elif move == "reword" and steps[at]["action"] in ("count-lines", "echo-input") and steps[at]["input"] is not None \
                and not steps[at].get("inputBindings"):
            steps[at]["input"] = "c\nd" if steps[at]["action"] == "count-lines" else {"reworded": rng.randint(0, 2)}
        elif move == "retype" and steps[at]["action"] == "count-lines":
            steps[at]["action"] = "echo-input"
        elif move == "insert" and "new" not in names:
            steps.insert(at, random_step(rng, "new", names[:at]))
            user = rng.choice(steps[at + 1:])
            if not user.get("inputFrom"):
                user["node"]["dependsOn"].append("new")
        elif move == "drop" and len(steps) > 1 and not any(names[at] in s["node"]["dependsOn"] for s in steps):
            del steps[at]
        elif move == "concurrency":
            flow["concurrency"] = {"steps": rng.randint(1, 4)}
        elif move == "reverse":
            # Dependency order is unchanged. Submission order is not part of a call.
            steps.reverse()
            return flow
    return flow


def calls(flow, result):
    """Independent restatement of what each handler was given, from finished outputs."""
    values = {o["id"]: o["value"] for o in result["outputs"]}
    made = {}
    for s in flow["steps"]:
        name = s["node"]["id"]
        if name not in values or s["action"].startswith("system/"):
            continue
        given = copy.deepcopy(s["input"])
        if s.get("inputFrom"):
            given = values[s["inputFrom"]["from"]]
        for binding in s.get("inputBindings", []):
            given["slot"][0] = values[binding["from"]]
        made[name] = json.dumps([name, s["action"], given, [(d, values[d]) for d in s["node"]["dependsOn"] if d in values]], sort_keys=True)
    return made


def differential(lab, seed, tag="fuzz"):
    rng = random.Random(seed)
    first = random_flow(rng)
    second = edited(rng, first)
    old, new, edit = f"{tag}-{seed}-old", f"{tag}-{seed}-scratch", f"{tag}-{seed}-edit"
    try:
        before, wanted = lab.drive(old, first), lab.drive(new, second)
    except AssertionError as error:
        if "unresolved_reference" in str(error) or "output_limit" in str(error):
            return None
        raise
    got = lab.advance({"runId": edit, "from": [old], "definition": second})
    assert shape(got) == shape(wanted), (seed, first, second, got, wanted)
    needed = set(calls(second, wanted).values()) - set(calls(first, before).values())
    executed = lab.invocations(edit + "/*")
    assert executed == len(needed) == got["executed"], (seed, executed, needed, second)
    eager = lab.advance({"runId": edit + "-eager", "from": [old], "definition": second}, policy="eager")
    assert shape(eager) == shape(wanted) and len(needed) <= eager["executed"] <= lab.invocations(new), (seed, eager)
    assert eager["waves"] <= got["waves"], (seed, eager, got)
    return lab.invocations(new), executed, eager["executed"]


def fuzz(lab, seed, count):
    total = ran = eager = used = 0
    for number in range(seed, seed + count):
        outcome = differential(lab, number)
        if outcome:
            used, total, ran, eager = used + 1, total + outcome[0], ran + outcome[1], eager + outcome[2]
    assert used > count * 0.8
    print(f"ok  {used} random edits match a from-scratch engine run; {ran} calls made of {total}, exactly the new ones (eager: {eager})")


# --- scenarios -----------------------------------------------------------------------------

def key_matches_engine(lab):
    lab.drive("key-1", {"name": "K", "steps": [step("é🚀", "echo-input", value=1), step("p", "publish-external")]})
    found = {row[0] for row in lab.sql("SELECT step_key_digest FROM flows_attempts WHERE run_id='key-1'")}
    assert found == {tool.attempt_digest("key-1", "echo-input", "é🚀", "compensable"), tool.attempt_digest("key-1", "publish-external", "p", "irreversible")}
    print("ok  step digests match the engine")


def today_refuses(lab):
    flow = {"name": "T", "steps": [step("a", "echo-input", value=1), step("b", "fail", ["a"])]}
    assert lab.drive("today", flow)["status"] == "failed"
    flow["steps"][1] = step("b", "summarize", ["a"])
    done = subprocess.run([lab.binary, "workflow-example", lab.db, lab.seen], capture_output=True,
                          input=json.dumps({"runId": "today", "hostId": "lab", "definition": flow}).encode())
    assert (done.returncode, done.stderr) == (1, b"plan_changed\n"), done
    got = lab.advance({"runId": "today-fixed", "from": ["today"], "definition": flow})
    assert (got["status"], got["executed"], got["seeded"]) == ("completed", 1, 1), got
    print("ok  engine answers plan_changed to an edited run; continuation repairs the failed step alone")


def outside_effects(lab):
    flow = {"name": "E", "steps": [step("draft", "echo-input", value="v1"), step("publish", "publish-external", ["draft"]),
                                   step("notes", "echo-input", ["publish"], "n1")]}
    lab.drive("effect", flow)
    later = copy.deepcopy(flow)
    later["steps"][2]["input"] = "n2"
    got = lab.advance({"runId": "effect-late", "from": ["effect"], "definition": later})
    assert got["executed"] == 1 and got["status"] == "completed"
    assert lab.sql("SELECT count(*) FROM flows_attempts WHERE run_id=? AND json_extract(meta_json,'$.tier')='irreversible'", got["runId"]) == [(1,)]
    early = copy.deepcopy(flow)
    early["steps"][0]["input"] = "v2"
    # The draft is new work and is kept. The second publish needs a decision.
    report = lab.refuse("effect_already_crossed", {"runId": "effect-early", "from": ["effect-late", "effect"], "definition": early})
    assert list(report["steps"]) == ["publish"]
    renamed = copy.deepcopy(flow)
    renamed["steps"][1]["node"]["id"] = renamed["steps"][2]["node"]["dependsOn"][0] = "ship"
    lab.refuse("effect_already_crossed", {"runId": "effect-renamed", "from": ["effect"], "definition": renamed})
    before = len(list(lab.seen.glob("*-publish-external")))
    got = lab.advance({"runId": "effect-early", "from": ["effect"], "definition": early, "allowEffects": ["publish"]})
    assert got["status"] == "completed" and len(list(lab.seen.glob("*-publish-external"))) == before + 1
    # An unedited step between the edit and the effect answers as before, so neither policy asks or repeats.
    deep = {"name": "E", "steps": [step("text", "count-lines", value="a"), step("mid", "echo-input", ["text"], "same"),
                                   step("post", "echo-input", ["mid"], "same"), step("publish", "publish-external", ["post"])]}
    lab.drive("effect-deep", deep)
    deep["steps"][0]["input"] = "a\nb"
    for policy, calls_made in (("content", 2), ("eager", 3)):
        got = lab.advance({"runId": f"effect-deep-{policy}", "from": ["effect-deep"], "definition": deep}, policy=policy)
        assert (got["status"], got["executed"]) == ("completed", calls_made), got
    before += 1
    # From-scratch reruns, the only route today, repeat the effect without a word.
    lab.drive("effect-scratch", later)
    assert len(list(lab.seen.glob("*-publish-external"))) == before + 2
    print("ok  finished outside effects are kept, never silently repeated, and repeat only when named")


def approvals(lab):
    flow = {"name": "A", "steps": [step("plan", "echo-input", value="v1"), step("ok", "system/wait-for", ["plan"], {"name": "ok"}),
                                   step("work", "summarize", ["plan", "ok"])]}
    parked = lab.drive("review", flow)
    lab.call(["deferred", "signal", "--state", lab.db, "--json"], {"token": parked["waitingToken"], "value": "yes"})
    assert lab.drive("review")["status"] == "completed"
    after = copy.deepcopy(flow)
    after["steps"].append(step("more", "summarize", ["work"]))
    got = lab.advance({"runId": "review-more", "from": ["review"], "definition": after})
    assert (got["status"], got["executed"]) == ("completed", 1), got
    changed = copy.deepcopy(flow)
    changed["steps"][0]["input"] = "v2"
    request = {"runId": "review-changed", "from": ["review"], "definition": changed}
    got = lab.advance(request)
    assert got["status"] == "suspended" and got["waitingToken"] and got["executed"] == 1
    lab.call(["deferred", "signal", "--state", lab.db, "--json"], {"token": got["waitingToken"], "value": "again"})
    got = lab.advance(request)
    assert (got["status"], shape(got)[1]["ok"], got["executed"]) == ("completed", "again", 2), got
    print("ok  an approval carries over only while what was approved is unchanged")


def chained(lab):
    flow = {"name": "C", "concurrency": {"steps": 3}, "steps": [step(f"s{i}", "summarize", [f"s{i-1}"] if i else []) for i in range(5)]}
    lab.drive("chain", flow)
    two, three = copy.deepcopy(flow), copy.deepcopy(flow)
    two["steps"][4] = step("s4", "echo-input", ["s3"], 2)
    one = lab.advance({"runId": "chain-2", "from": ["chain"], "definition": two})
    three["steps"][4] = step("s4", "echo-input", ["s3"], 3)
    got = lab.advance({"runId": "chain-3", "from": [one["runId"]], "definition": three})
    assert (one["executed"], got["executed"], got["seeded"]) == (1, 1, 4)
    back = lab.advance({"runId": "chain-4", "from": [got["runId"]], "definition": flow})
    assert back["executed"] == 0 and shape(back) == shape(lab.drive("chain"))
    again = lab.drive(back["runId"])
    assert shape(again) == shape(back)
    seq = lab.sql("SELECT max(seq) FROM flows_journal_events WHERE run_id=? AND event_type='flows.engine.attempt-finished'", got["runId"])[0][0]
    fork = lab.call(["time-travel", "create-root-fork", "--state", lab.db, "--json"],
                    {"runId": got["runId"], "frame": {"seq": seq, "lineageId": got["runId"]}})["runId"]
    assert shape(lab.drive(fork)) == shape(got)
    print("ok  continuations chain, undo without work, and stay ordinary runs the engine can replay and fork")


def partial_waves(lab):
    """A wave that only passes a value along must not be mistaken for a call that produced it."""
    flow = {"name": "P", "steps": [step("s0", "summarize"), step("s1", "summarize", ["s0"]), step("s2", "summarize", ["s1"]),
                                   step("s3", "summarize", ["s2"])]}
    lab.drive("partial", flow)
    flow["steps"][0] = step("s0", "echo-input", value=1)
    cut = copy.deepcopy(flow)
    cut["steps"][1] = step("s1", "summarize")
    for label, name in ((tool.PARTIAL_SEED, "sound"), (tool.SEED, "mutant")):
        with mock.patch.object(tool, "PARTIAL_SEED", label):
            lab.advance({"runId": f"partial-{name}", "from": ["partial"], "definition": flow})
        got = lab.advance({"runId": f"partial-{name}-cut", "from": [f"partial-{name}"], "definition": cut})
        assert (shape(got)[1]["s1"] == []) == (name == "sound"), (name, got)
    print("ok  values passed through a partial wave are not reused as calls; unlabelled, they would be")


def interrupted(lab):
    """Kill the planner between any two engine calls, then ask again."""
    flow = {"name": "I", "concurrency": {"steps": 2}, "steps": [step(f"s{i}", "summarize", [f"s{i-1}"] if i else []) for i in range(4)]}
    lab.drive("crash", flow)
    flow["steps"][2] = step("s2", "echo-input", ["s1"], "new")
    clean = lab.advance({"runId": "crash-clean", "from": ["crash"], "definition": flow})
    points = 0
    for cut in range(1, 60):
        request = {"runId": f"crash-{cut}", "hostId": "lab", "from": ["crash"], "definition": flow}
        code = ("import os,sys,json;sys.path.insert(0,sys.argv[1]);import continue_run as t\n"
                "real=t.Engine.call\n"
                "def call(self,*a,**k):\n    r=real(self,*a,**k)\n    if self.calls==int(sys.argv[5]): os._exit(9)\n    return r\n"
                "t.Engine.call=call;e=t.Engine(*sys.argv[2:5]);t.Continuation(e,json.load(sys.stdin),'content').execute()")
        died = subprocess.run([sys.executable, "-c", code, SCRIPT.parent, lab.binary, lab.db, lab.seen, str(cut)],
                              input=json.dumps(request).encode(), capture_output=True, timeout=60)
        if died.returncode != 9:
            assert died.returncode == 0, died
            break
        points += 1
        got = lab.advance(request)
        assert shape(got) == shape(clean) and got["executed"] == clean["executed"], (cut, got, clean)
    assert points > 10
    print(f"ok  planner death at each of {points} engine calls repeats no work")


def watched(lab):
    flow = {"name": "W", "steps": [step(f"s{i}", "summarize", [f"s{i-1}"] if i else []) for i in range(6)]}
    lab.drive("watch", flow)
    flow["steps"][5] = step("s5", "echo-input", ["s4"], "new")
    with open(lab.root / "watch.log", "wb") as log:
        watcher = subprocess.Popen([lab.binary, "workflow-watch", lab.db, lab.seen], stdin=subprocess.PIPE, stdout=log, stderr=log)
        watcher.stdin.write(b'{"hostId":"lab","pollMillis":50}')
        watcher.stdin.close()
        try:
            busy = 0
            for number in range(12):
                request = {"runId": f"watch-{number}", "from": ["watch"], "definition": flow}
                for _ in range(100):
                    try:
                        got = lab.advance(request)
                        break
                    except tool.Refused as refusal:
                        assert refusal.report["error"] in ("busy", "persistence_failed"), refusal.report
                        busy += 1
                        time.sleep(0.05)
                assert (got["status"], got["executed"]) == ("completed", 1), got
        finally:
            watcher.terminate()
            watcher.wait(10)
    print(f"ok  a 50 ms watcher on the same database never runs a half-seeded plan ({busy} retries after losing a claim)")


def limits(lab):
    big = "x" * 600_000
    flow = {"name": "L", "steps": [step("a", "echo-input", value=big), step("b", "echo-input", value=big), step("c", "echo-input", value=1)]}
    lab.drive("large", flow)
    flow["steps"][2]["input"] = 2
    got = lab.advance({"runId": "large-ok", "from": ["large"], "definition": flow})
    assert (got["status"], got["executed"]) == ("completed", 1)
    lab.refuse("run_not_found", {"runId": "none", "from": ["missing"], "definition": flow})
    lab.refuse("invalid_definition", {"runId": "loop", "from": ["large"], "definition": {"name": "L", "steps": [step("a", "echo-input", ["a"])]}})
    lab.refuse("unknown_action", {"runId": "odd", "from": ["large"], "definition": {"name": "L", "steps": [step("a", "nope")]}})
    print("ok  1.2 MB of recorded results carry over; bad requests refuse before any run is created")


def other_versions(lab, other):
    flow = {"name": "V", "steps": [step("a", "agent-sim", value={"prompt": "p"}), step("b", "summarize", ["a"])]}
    lab.drive("version", flow)
    got = lab.advance({"runId": "version-same", "from": ["version"], "definition": flow})
    assert got["executed"] == 0
    got = lab.advance({"runId": "version-new", "from": ["version"], "definition": flow}, binary=other)
    assert got["executed"] == 2, got
    with mock.patch.object(tool.Source, "matches_host", lambda *_: True):
        got = lab.advance({"runId": "version-mutant", "from": ["version"], "definition": flow}, binary=other)
    assert got["executed"] == 0, "the version control did not depend on the version check"
    print("ok  a host with a different action version reuses nothing; removing the check makes it reuse stale work")


def mutants(binary, seed, count):
    """The differential check has to notice a wrong reuse rule."""
    real = tool.content
    broken = {
        "ignores dependency values": lambda s, i, d: real(s, i, [name for name, _ in d]),
        "ignores resolved input": lambda s, i, d: real(s, None, d),
        "ignores the action": lambda s, i, d: real({**s, "action": ""}, i, d),
    }
    for name, rule in broken.items():
        with tempfile.TemporaryDirectory() as root, mock.patch.object(tool, "content", rule):
            lab, caught = Lab(binary, root), None
            for number in range(seed, seed + count):
                try:
                    differential(lab, number, "mutant")
                except (AssertionError, tool.Refused):
                    caught = number - seed + 1
                    break
        assert caught, f"undetected mutant: {name}"
        print(f"ok  mutant that {name} is caught after {caught} cases")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--cases", type=int, default=60)
    parser.add_argument("--seed", type=int, default=4041)
    parser.add_argument("--other-host", type=Path)
    options = parser.parse_args()
    binary = options.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="blood-continue-test-") as root:
        lab = Lab(binary, root)
        for check in (key_matches_engine, today_refuses, outside_effects, approvals, chained, partial_waves, interrupted, watched, limits):
            check(lab)
        if options.other_host:
            other_versions(lab, options.other_host.resolve())
        else:
            print("--  version control not run: pass --other-host")
        fuzz(lab, options.seed, options.cases)
        assert lab.sql("PRAGMA integrity_check") == [("ok",)] and lab.sql("PRAGMA foreign_key_check") == []
        assert lab.sql("SELECT count(*) FROM flows_runs WHERE status='running'") == [(0,)]
    mutants(binary, options.seed, max(options.cases, 200))


if __name__ == "__main__":
    main()
