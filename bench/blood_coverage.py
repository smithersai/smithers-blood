"""Replay the frozen targets on their passing baselines with the instrumented VM."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from blood_history import compiler, install, observations, source


def tasks(info):
    for i, g in enumerate(info["groups"]):
        for direction in ("reverse", "forward"):
            if direction == "forward" and i < info["firstTestGroup"]:
                continue
            if g[direction]["count"]:
                yield g, direction


def capture(repo, group, direction):
    revision = group["rev" if direction == "reverse" else "parent"]
    baseline = source(repo, revision, group["package"])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "src"
        root.mkdir()
        install(root, baseline)
        listing = compiler(root, "test", "--list", timeout=120)
        choices = {}
        for choice in listing["choices"]:
            name = choice["name"]
            target = choice["path"] + "#" + name
            key = hashlib.sha256(target.encode()).hexdigest()
            if key in choices:
                raise ValueError("duplicate target")
            choices[key] = name
        request = dict(
            commit=revision,
            at=group["timestamp"] * 1000,
            changed=group["changed"],
            check=compiler(root, "check", timeout=120),
            map=compiler(root, "map", "--outline", "--sig", "--all", timeout=120),
            listing=listing,
            reaching=compiler(root, "test", "--list", "--all-reaching", *group["changed"], timeout=120),
            traces=[],
        )
        for key in group[direction]["targets"]:
            name = choices[key]
            if name.startswith("-") or "/" in name or name.endswith(".blood"):
                raise ValueError("expected a test name")
            report = compiler(root, "test", "--engine", "vm", "--trace", name, timeout=480)
            (choice,) = report["choices"]
            if not report["ok"] or not choice["observation"].get("coverage"):
                raise ValueError(
                    f"expected a passing instrumented VM run for {name}, got {choice['observation']['stop']}"
                )
            request["traces"].append(report)
    return request


def analyze(cli, request, group, direction):
    result = subprocess.run(
        [cli, "predict", "blood", "analyze"],
        input=json.dumps(request).encode(),
        capture_output=True,
        timeout=120,
        check=True,
    )
    evidence = json.loads(result.stdout)["evidence"]
    keys = []
    for report in request["traces"]:
        (choice,) = report["choices"]
        keys.append((choice["path"], choice["name"]))
    expected = group[direction]
    rows = observations(evidence, keys)
    if (
        len(rows) != expected["count"]
        or [hashlib.sha256(t["trace"]["target"].encode()).hexdigest() for t in rows] != expected["targets"]
        or sum(t["trace"]["events"] for t in rows) != expected["totalEvents"]
        or sum(len(t["trace"]["history"]) for t in rows) != expected["retainedEvents"]
        or sum(t["trace"]["truncated"] for t in rows) != expected["truncated"]
    ):
        raise ValueError("changed VM observations")
    return dict(rev=group["rev"], direction=direction, compiler=evidence["compilerHash"], rows=rows)


def path_for(directory, group, direction):
    return directory / (group["rev"] + "-" + direction + ".json.gz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("repo", "cli", "directory", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    info = json.loads((args.directory / "manifest.json").read_text())

    def collect(task):
        group, direction = task
        path = path_for(args.output, group, direction)
        if path.exists():
            return
        try:
            request = capture(args.repo, group, direction)
            record = analyze(args.cli.resolve(), request, group, direction)
            tmp = path.with_suffix(".tmp")
            with gzip.open(tmp, "wt", compresslevel=3) as f:
                json.dump(record, f, separators=(",", ":"))
            tmp.replace(path)
            print(path.name, len(record["rows"]), flush=True)
        except Exception as error:
            print("FAILED", path.name, repr(error), flush=True)
            return False
        return True

    with ThreadPoolExecutor(args.workers) as pool:
        pending = sorted(tasks(info), key=lambda t: -t[0][t[1]]["totalEvents"])
        if False in list(pool.map(collect, pending)):
            raise SystemExit("incomplete replay")
