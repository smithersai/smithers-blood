#!/usr/bin/env python3
"""Time four ways to get the result of an edited workflow.

usage: bench.py AGENT_HOST [--reps N] [--scale F] [--only NAME ...]

AGENT_HOST is smithers-blood built with bench-host.diff, which adds one action that
waits a stated time in place of a model call. The engine itself is unchanged.

  today    the original engine runs the edited definition as a new run
  frame    MODEL of a time-travel fork that accepts an edited definition: keep what
           finished before the first changed step started. The original refuses this.
  content  continue_run.py: keep every call whose inputs are unchanged, wherever it ran
  eager    the same rule, but wait for an unchanged answer only behind steps the user edited
"""

import argparse
import copy
import json
import os
from pathlib import Path
import platform
import signal
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_continue import Lab, SCRIPT, shape, step  # noqa: E402


def agent(name, ms, after=(), prompt="", **fields):
    return step(name, "agent-sim", after, {"prompt": prompt or f"do {name}", "ms": ms, **fields})


def feature_flow(scale):
    ms = lambda base, i=0: round((base + 137 * i % 500) * scale)
    scans = [f"scan{i}" for i in range(6)]
    steps = [agent(n, ms(600, i), returns={"finding": i}) for i, n in enumerate(scans)]
    steps += [agent("synthesis", ms(1500), scans), agent("design", ms(1200), ["synthesis"])]
    steps += [agent(f"code{i}", ms(1000, i), ["design"]) for i in range(6)]
    steps += [agent(f"check{i}", ms(500, i), [f"code{i}"]) for i in range(6)]
    steps += [agent("review", ms(1200), [f"check{i}" for i in range(6)]), agent("notes", ms(400), ["review"])]
    return {"name": "Feature", "concurrency": {"steps": 4}, "steps": steps}


def find(flow, name):
    return next(s for s in flow["steps"] if s["node"]["id"] == name)


def scenarios(scale):
    base = feature_flow(scale)

    def edit(change, start=base):
        after = copy.deepcopy(start)
        change(after)
        return start, after

    broken = copy.deepcopy(base)
    find(broken, "review")["input"]["fail_"] = True
    chain = {"name": "Chain", "concurrency": {"steps": 4},
             "steps": [agent(f"c{i}", round(200 * scale), [f"c{i-1}"] if i else []) for i in range(30)]}
    wide = {"name": "Wide", "concurrency": {"steps": 4}, "steps": [agent(f"w{i}", 0, [f"w{i-10}"] if i >= 10 else []) for i in range(200)]}
    reword = lambda name: lambda flow: find(flow, name)["input"].update(prompt="reworded")
    return {
        "repair a failed review": edit(lambda f: find(f, "review")["input"].pop("fail_"), broken),
        "add a final step": edit(lambda f: f["steps"].append(agent("announce", round(400 * scale), ["notes"]))),
        "reword one of six branches": edit(reword("code3")),
        "reword a scan, same finding": edit(reword("scan2")),
        "reword the design": edit(reword("design")),
        "raise concurrency only": edit(lambda f: f.update(concurrency={"steps": 6})),
        "adverse: every answer changes": edit(lambda f: find(f, "scan0")["input"].update(returns={"finding": "new"})),
        "adverse: 30-step chain, first changed": edit(reword("c0"), chain),
        "adverse: 200 instant steps, last changed": edit(reword("w199"), wide),
    }


def timed(command, body):
    began = time.monotonic()
    done = subprocess.run([str(c) for c in command], input=json.dumps(body).encode(), capture_output=True)
    assert done.returncode == 0, done
    return (time.monotonic() - began) * 1000, json.loads(done.stdout)


def compare(binary, name, before, after, reps):
    with tempfile.TemporaryDirectory(prefix="blood-continue-bench-") as root:
        lab = Lab(binary, root)
        lab.drive("source", before)
        rows, wanted = {}, None
        for rep in range(reps):
            for way in ("today", "frame", "content", "eager"):
                run = f"{way}-{rep}"
                if way == "today":
                    ms, got = timed([binary, "workflow-example", lab.db, lab.seen], {"runId": run, "hostId": "lab", "definition": after})
                    made = lab.invocations(run)
                else:
                    ms, got = timed([sys.executable, SCRIPT, "run", binary, lab.db, lab.seen, "--policy", way],
                                    {"runId": run, "hostId": "lab", "from": ["source"], "definition": after})
                    made = lab.invocations(run + "/*")
                wanted = wanted or shape(got)
                assert shape(got) == wanted, (name, way)
                rows.setdefault(way, []).append((ms, made))
        return {way: {"ms": round(statistics.median(m for m, _ in seen)), "min": round(min(m for m, _ in seen)),
                      "max": round(max(m for m, _ in seen)), "calls": seen[0][1]} for way, seen in rows.items()}


def killed(binary, scale):
    """SIGKILL the planner and its engine halfway through, then ask again."""
    before, after = scenarios(scale)["reword the design"]
    with tempfile.TemporaryDirectory(prefix="blood-continue-kill-") as root:
        lab = Lab(binary, root)
        lab.drive("source", before)
        wanted = shape(lab.drive("scratch", after))
        body = {"runId": "edit", "hostId": "lab", "from": ["source"], "definition": after}
        command = [sys.executable, str(SCRIPT), "run", str(binary), str(lab.db), str(lab.seen)]
        first = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        first.stdin.write(json.dumps(body).encode())
        first.stdin.close()
        time.sleep(3.2 * scale + 0.3)
        os.killpg(first.pid, signal.SIGKILL)
        first.wait()
        calls = lambda: len(list(lab.seen.glob("*-agent-sim-*")))
        done = lab.sql("SELECT count(*) FROM flows_attempts WHERE run_id GLOB 'edit/*' AND state='succeeded'")[0][0]
        cut = calls()
        ms, got = timed(command, body)
        assert shape(got) == wanted
        base = len(before["steps"]) + len(after["steps"])
        return {"calls before kill": cut - base, "rows finished before kill": done, "calls after": calls() - cut, "resumeMs": round(ms)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--scale", type=float, default=0.4)
    parser.add_argument("--only", nargs="*")
    options = parser.parse_args()
    binary = options.binary.resolve()
    print(f"{platform.platform()} cpus={os.cpu_count()} reps={options.reps} scale={options.scale} load={os.getloadavg()[0]:.2f}")
    print(f"{'edit':42}{'way':9}{'median ms':>10}{'min':>8}{'max':>8}{'calls':>7}")
    for name, (before, after) in scenarios(options.scale).items():
        if options.only and not any(o in name for o in options.only):
            continue
        for way, row in compare(binary, name, before, after, options.reps).items():
            print(f"{name:42}{way:9}{row['ms']:>10}{row['min']:>8}{row['max']:>8}{row['calls']:>7}", flush=True)
    if not options.only or "kill" in options.only:
        print("killed halfway:", json.dumps(killed(binary, options.scale)))


if __name__ == "__main__":
    main()
