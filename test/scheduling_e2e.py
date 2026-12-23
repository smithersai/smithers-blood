"""Check the installed admission and virtual graph coordinator commands."""

import json
from pathlib import Path
from random import Random
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()
MAX_SAFE = 2**53 - 1


def run(verb, value, error=None, timeout=6):
    result = subprocess.run(
        [binary, "plan", verb], input=json.dumps(value).encode(),
        capture_output=True, timeout=timeout,
    )
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert result.stderr.decode().strip() == error, result.stderr
        return None
    assert result.returncode == 0 and not result.stderr, (result.returncode, result.stderr)
    return json.loads(result.stdout)


def policy(value):
    limits = value.get("concurrency", {})
    held = value["active"].copy()
    remaining = value["ready"].copy()
    accepted = []
    while held["steps"] < limits.get("steps", MAX_SAFE):
        possible = [
            c for c in remaining
            if c["node"]["kind"] != "agent" or held["agents"] < limits.get("agents", MAX_SAFE)
        ]
        if not possible:
            break
        pick = min(possible, key=ranking)
        accepted.append(pick)
        remaining.remove(pick)
        held["steps"] += 1
        held["agents"] += pick["node"]["kind"] == "agent"
    refused = [{**c, "waited": min(c["waited"] + 1, MAX_SAFE)} for c in sorted(remaining, key=ranking)]
    return {"admitted": accepted, "deferred": refused, "agents": held["agents"] - value["active"]["agents"]}


def ranking(candidate):
    return (-(candidate["node"]["priority"] + candidate["waited"]), candidate["order"])


def node(name, priority=0, kind="step", dependencies=()):
    return {"id": name, "kind": kind, "priority": priority, "dependsOn": list(dependencies)}


def candidate(name, order, priority=0, waited=0, kind="step"):
    return {"node": {k: v for k, v in node(name, priority, kind).items() if k != "dependsOn"},
            "order": order, "waited": waited}


def graph(value):
    # Reference reconstructs readiness from the set of completed IDs on each pass.
    plan = value["plan"]
    nodes = plan["nodes"]
    times = value.get("durationsMs", [1] * len(nodes))
    unsettled = {i for i in range(len(nodes))}
    completed = set()
    active = {}
    age = [0] * len(nodes)
    now = 0
    trace = []
    while unsettled or active:
        ready = [
            candidate(n["id"], i, n["priority"], age[i], n["kind"])
            for i, n in enumerate(nodes)
            if i in unsettled and set(n["dependsOn"]).issubset(completed)
        ]
        held = dict(steps=len(active), agents=sum(nodes[i]["kind"] == "agent" for i in active))
        admission = policy({"concurrency": value.get("concurrency", {}), "active": held, "ready": ready})
        for c in admission["deferred"]:
            age[c["order"]] = c["waited"]
        for c in admission["admitted"]:
            index = c["order"]
            active[index] = now + times[index]
            unsettled.remove(index)
            trace.append(dict(kind="started", id=c["node"]["id"], atMs=now, waited=c["waited"]))
        now, index = min((until, i) for i, until in active.items())
        del active[index]
        completed.add(nodes[index]["id"])
        trace.append(dict(kind="settled", id=nodes[index]["id"], atMs=now))
    return {"planId": plan["planId"], "elapsedMs": now, "events": trace}


idle = {"steps": 0, "agents": 0}
ordinary = candidate("first", 0)
for value, field in [
    ({"concurrency": {"steps": 0}, "active": idle, "ready": []}, "concurrency.steps"),
    ({"concurrency": {"agents": MAX_SAFE + 1}, "active": idle, "ready": []}, "concurrency.agents"),
    ({"active": {"steps": 0, "agents": 1}, "ready": []}, "active.agents cannot exceed active.steps"),
    ({"active": {"steps": MAX_SAFE + 1, "agents": 0}, "ready": []}, "active.steps"),
    ({"active": idle, "ready": [ordinary, ordinary]}, "candidate ids must be non-empty and unique"),
    ({"active": idle, "ready": [ordinary, candidate("second", 0)]}, "candidate plan positions must be unique"),
    ({"active": idle, "ready": [candidate("x", MAX_SAFE + 1)]}, "candidate.order"),
    ({"active": idle, "ready": [candidate("x", 0, MAX_SAFE + 1)]}, "candidate.priority"),
    ({"active": idle, "ready": [candidate("x", 0, -MAX_SAFE - 1)]}, "candidate.priority"),
    ({"active": idle, "ready": [candidate("x", 0, waited=MAX_SAFE + 1)]}, "candidate.waited"),
    ({"active": idle, "ready": [candidate("x", 0, kind="unknown")]}, "invalid candidate kind"),
]:
    run("admit", value, "RangeError: " + field)

run("admit", {"active": idle, "ready": [candidate("x", -1)]}, "InvalidInput")
run("admit", {"active": idle, "ready": [candidate("x", 0, 0.5)]}, "InvalidInput")
run("admit", {"active": idle, "ready": [candidate("x", 0, waited=-1)]}, "InvalidInput")
run("admit", {"ignored": " " * (16 * 1024 * 1024)}, "ResourceLimitError")

base = {"planId": "release", "flow": "checks"}
run("rehearse", {"plan": {**base, "planId": "", "nodes": []}}, "PlanError: invalid_node")
run("rehearse", {"plan": {**base, "flow": "", "nodes": []}}, "PlanError: invalid_node")
run("rehearse", {"plan": {**base, "nodes": [node("a")]}, "durationsMs": []}, "PlanError: invalid_plan")
for nodes, code in [
    ([node("a", dependencies=["b"]), node("b", dependencies=["a"])], "cycle"),
    ([node("a", dependencies=["a"])], "cycle"),
    ([node("a", dependencies=["b"])], "unknown_dependency"),
    ([node("a"), node("a")], "duplicate_node"),
    ([node("a"), node("b", dependencies=["a", "a"])], "invalid_plan"),
    ([node("")], "invalid_node"),
    ([node(str(i)) for i in range(10001)], "graph_too_large"),
]:
    run("rehearse", {"plan": {**base, "nodes": nodes}}, "PlanError: " + code)
run("rehearse", {"plan": {**base, "nodes": [node("a"), node("b", dependencies=["a"])]},
                  "durationsMs": [MAX_SAFE, 1]}, "PlanError: invalid_plan")

# The final node appears first in the persisted array. Its prerequisites
# nevertheless have to settle, and the short branch can open while the agent runs.
specific = {
    "plan": {**base, "nodes": [
        node("publish", dependencies=["agent", "independent"]),
        node("agent", 9, "agent"), node("short"), node("independent", dependencies=["short"]),
    ]},
    "concurrency": {"steps": 2, "agents": 1},
    "durationsMs": [1, 5, 1, 1],
}
actual = run("rehearse", specific)
assert actual == graph(specific)
assert [(event["id"], event["atMs"]) for event in actual["events"] if event["kind"] == "started"] == [
    ("agent", 0), ("short", 0), ("independent", 1), ("publish", 5),
]
assert run("rehearse", {"plan": {**base, "nodes": []}}) == {"planId": "release", "events": [], "elapsedMs": 0}

# At the same virtual timestamp A is observed first. Its successor C can take
# the available permit before B's settlement even though B opens higher priorities.
simultaneous = {
    "plan": {**base, "nodes": [
        node("A"), node("B"), node("C", dependencies=["A"]),
        node("D", 10, dependencies=["B"]), node("E", 10, dependencies=["B"]),
    ]},
    "concurrency": {"steps": 2}, "durationsMs": [1, 1, 5, 1, 1],
}
observed = run("rehearse", simultaneous)
assert observed == graph(simultaneous)
assert [(event["id"], event["atMs"]) for event in observed["events"] if event["kind"] == "started"] == [
    ("A", 0), ("B", 0), ("C", 1), ("D", 1), ("E", 2),
]
ab = simultaneous["plan"]["nodes"]
ab[0], ab[1] = ab[1], ab[0]
swapped = run("rehearse", simultaneous)
assert swapped == graph(simultaneous)
assert [(event["id"], event["atMs"]) for event in swapped["events"] if event["kind"] == "started"] == [
    ("B", 0), ("A", 0), ("D", 1), ("E", 1), ("C", 2),
]

# This is the largest allowed ready set and the narrowest usable step cap.
wide = {"plan": {**base, "nodes": [node(str(i)) for i in range(10000)]}, "concurrency": {"steps": 1}}
largest = run("rehearse", wide, timeout=30)
assert largest["elapsedMs"] == 10000 and len(largest["events"]) == 20000
assert all(start["id"] == end["id"] == str(i) and end["atMs"] == i + 1
           for i, (start, end) in enumerate(zip(largest["events"][::2], largest["events"][1::2])))

seed = 27814
random = Random(seed)
for case in range(128):
    ready = [
        candidate(str(i), i, random.choice([-MAX_SAFE, -1, 0, 1, MAX_SAFE]),
                  random.choice([0, 1, 2, MAX_SAFE - 1, MAX_SAFE]), random.choice(["step", "agent", "merge"]))
        for i in range(random.randrange(16))
    ]
    random.shuffle(ready)
    active = random.randrange(8)
    value = {"active": {"steps": active, "agents": random.randrange(active + 1)}, "ready": ready,
             "concurrency": {"steps": random.randrange(1, 6), "agents": random.randrange(1, 6)}}
    assert run("admit", value) == policy(value), case

for case in range(96):
    entries = []
    for i in range(random.randrange(1, 18)):
        parents = [str(j) for j in range(i) if random.randrange(5) == 0]
        entries.append((node(str(i), random.randrange(-3, 4), random.choice(["step", "agent", "merge"]), parents),
                        random.randrange(7)))
    random.shuffle(entries)
    value = {"plan": {**base, "nodes": [n for n, _ in entries]}, "durationsMs": [d for _, d in entries],
             "concurrency": {"steps": random.randrange(1, 5), "agents": random.randrange(1, 4)}}
    assert run("rehearse", value) == graph(value), case

print(f"Native scheduling matched 128 generated admission decisions and 96 generated graph traces (seed {seed}).")
