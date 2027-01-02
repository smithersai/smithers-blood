"""Replay pinned standalone Blood packages, using only offline VM tests.

No failures inferred from commit titles, coverage, build errors or timeouts.
See the paired benchmark guide for the sampling frame and replay direction.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

TIP = "1f7a3e70daf0a86c76dc4e900b9134060b5b3d7b"
FIRST = "0dd4e6af33eadb6048b8a9a6fe27812d0e865388"
PACKAGES = set(
    "html math regex motion bibtex sketch trie color yaml syntax csv toml decimal msgpack flac snappy noise graph semver".split()
)
TEST = re.compile(r'(?m)^test\s+"([^"\\]+)"')
FUNC = re.compile(r"(?m)^(?:(?:pub|priv|inline|unsafe|export)\s+)*fn\s+([\w.]+)")
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=120)


def is_test(path):
    # "shortest.blood" is a graph implementation, "shortest_tests.blood" is its suite.
    return bool(re.search(r"(?:^|/|_)tests?(?:_|/|\.)", path))


def candidates(repo):
    log = git(repo, "log", "--first-parent", "--max-count=2200", "--format=%H%x09%ct%x09%s", TIP).decode()
    if not log.splitlines()[-1].startswith(FIRST):
        raise ValueError("incomplete first-parent history")
    yield from fixes(repo, log, PACKAGES)


def fixes(repo, log, packages_allowed=None):
    for row in reversed(log.splitlines()):
        rev, timestamp, title = row.split("\t", 2)
        if not title.startswith("fix"):
            continue
        paths = (
            git(repo, "diff", "--name-only", "--no-renames", rev + "^", rev, "--", "pkg")
            .decode()
            .splitlines()
        )
        paths = [p for p in paths if p.endswith(".blood")]
        packages = {p.split("/")[1] for p in paths}
        if len(packages) != 1 or (packages_allowed is not None and not packages <= packages_allowed):
            continue
        (pkg,) = packages
        files = [p.removeprefix("pkg/" + pkg + "/") for p in paths]
        tests = [p for p in files if is_test(p)]
        changed = [p for p in files if p not in tests]
        if not tests or not changed or "package.blood" in files:
            continue
        parent = git(repo, "rev-parse", rev + "^").decode().strip()
        yield dict(
            rev=rev, parent=parent, timestamp=int(timestamp), package=pkg, tests=tests, changed=changed
        )


def source(repo, revision, package):
    # Only copy regular Blood source blobs, never shell scripts, links or build tools.
    root = revision + ":pkg/" + package
    entries = git(repo, "ls-tree", "-r", root).decode().splitlines()
    blobs = {}
    for entry in entries:
        props, path = entry.split("\t", 1)
        if not path.endswith(".blood"):
            continue
        if not props.startswith("100644 blob ") or ".." in Path(path).parts or Path(path).is_absolute():
            raise ValueError("unexpected tree entry")
        blobs[path] = props.split()[-1]
    request = "".join(blob + "\n" for blob in blobs.values()).encode()
    output = BytesIO(
        subprocess.check_output(["git", "-C", str(repo), "cat-file", "--batch"], input=request, timeout=150)
    )
    files = {}
    for path, blob in blobs.items():
        header = output.readline().decode().split()
        if len(header) != 3 or header[:2] != [blob, "blob"]:
            raise ValueError("missing source blob")
        files[path] = output.read(int(header[2])).decode()
        if output.read(1) != b"\n":
            raise ValueError("short source blob")
    return files


def install(root, files):
    for p in root.rglob("*.blood"):
        if str(p.relative_to(root)) not in files:
            p.unlink()
    for path, text in files.items():
        file = root / path
        if file.exists() and file.read_text() == text:
            continue
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)


def compiler(root, *args, timeout=30):
    env = dict(PATH=os.environ["PATH"], HOME=str(root.parent), BLOOD_JOBS="1", BLOOD_NO_VERDICT_CACHE="1")
    if timeout > 30 and "--trace" in args:
        env["BLOOD_TEST_TIMEOUT_MS"] = str((timeout - 30) * 1000)
    p = subprocess.run(
        ["blood", "--json", *args, *(["--offline"] if args[0] == "test" else [])],
        cwd=root,
        env=env,
        capture_output=True,
        timeout=timeout,
    )
    data = json.loads(p.stdout)
    if p.returncode != data.get("exit_code", 0) or p.returncode not in (0, 1):
        raise ValueError(
            "compiler refusal " + args[0] + " " + str(data.get("error", data.get("refused", "")))
        )
    return data


def bodies(text):
    matches = list(TEST.finditer(text))
    return {
        m[1]: text[m.start() : matches[i + 1].start() if i + 1 < len(matches) else len(text)].strip()
        for i, m in enumerate(matches)
    }


def test_body(spec, files):
    path, name = spec
    for label, body in bodies(files.get(path, "")).items():
        if name == label or name.endswith("." + label):
            return body
    return ""


def choose(rev, listing, fixed, old, tests, forward=False):
    eligible = []
    for c in listing["choices"]:
        key = (c["path"], c["name"])
        if c["path"] not in tests or not test_body(key, fixed):
            continue
        if c["name"].startswith("-") or c["name"].endswith(".blood") or "/" in c["name"]:
            continue
        eligible.append(key)
    ordered = sorted(eligible, key=lambda k: hashlib.sha256((rev + "\0" + k[1]).encode()).digest())
    touched = [k for k in ordered if test_body(k, fixed) != test_body(k, old)]
    unchanged = [k for k in ordered if k not in touched]
    return sorted(unchanged[:2] if forward else touched[:3] + unchanged[:6])


def trace(root, key, timeout=30):
    try:
        run = compiler(root, "test", "--engine", "vm", "--trace", key[1], timeout=timeout)
        if run["executed"] != 1 or run["picked"] != 1 or run["refused"] or run["skipped"]:
            return None
        (c,) = run["choices"]
        o = c["observation"]
        if (c["path"], c["name"]) != key or c["cached"] or o["engine"] != "vm" or o["ran"] != 1:
            return None
        if run["ok"] and run["passed"] == 1 and o["stop"] == "Complete":
            return run
        if (
            not run["ok"]
            and run["failed"] == 1
            and o["stop"] == "Failed"
            and o["detail"].startswith("assertion_failed")
        ):
            return run
    except (ValueError, subprocess.TimeoutExpired):
        pass
    return None


def standalone(fixed, old):
    manifest = re.sub(r"//[^\n]*", "", fixed.get("package.blood", ""))
    return bool(
        re.fullmatch(
            r'\s*Package\s*\{\s*name:\s*"\w+"\s*(?:src:\s*"\."\s*)?caps:\s*\[\s*\]\s*\}\s*', manifest
        )
    ) and fixed["package.blood"] == old.get("package.blood")


def replay(repo, meta, cli, forward=False, instrumented=False):
    rev, parent, pkg = meta["rev"], meta["parent"], meta["package"]
    fixed, old = [source(repo, r, pkg) for r in (rev, parent)]
    if not standalone(fixed, old):
        raise ValueError("not standalone pure or changed manifest")
    timeout = 120 if instrumented else 30
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "src"
        root.mkdir()
        baseline = old if forward else fixed
        install(root, baseline)
        listing = compiler(root, "test", "--list", timeout=timeout)
        selected = choose(rev, listing, baseline, fixed if forward else old, meta["tests"], forward)
        if not selected:
            raise ValueError("no eligible test")
        check = compiler(root, "check", timeout=timeout)
        outline = compiler(root, "map", "--outline", "--sig", "--all", timeout=timeout)
        reach = compiler(root, "test", "--list", "--all-reaching", *meta["changed"], timeout=timeout)
        start = time.monotonic()
        prior = {}
        for key in selected:
            result = trace(root, key, timeout=480 if instrumented else 30)
            if result and result["ok"]:
                prior[key] = result
        elapsed = time.monotonic() - start
        if not prior:
            raise ValueError("no prior pass")
        request = dict(
            commit=parent if forward else rev,
            at=meta["timestamp"] * 1000,
            changed=meta["changed"],
            check=check,
            map=outline,
            listing=listing,
            reaching=reach,
            traces=list(prior.values()),
        )
        a = subprocess.run(
            [cli, "predict", "blood", "analyze"],
            input=json.dumps(request).encode(),
            capture_output=True,
            timeout=30,
        )
        if a.returncode:
            raise ValueError("plugin validation")
        evidence = json.loads(a.stdout)["evidence"]
        # Freeze the predictors before running any regression labels.
        rows = observations(evidence, prior)
        trial = fixed.copy()
        if not forward:
            for f in meta["changed"]:
                if f in old:
                    trial[f] = old[f]
                else:
                    trial.pop(f, None)
        install(root, trial)
        target = compiler(root, "test", "--list", timeout=timeout)
        labels = []
        for row in rows:
            key = (row["file"], row["name"])
            result = trace(root, key, timeout=480 if instrumented else 30)
            if not result or result["head"] != target["head"]:
                continue
            row.update(y=int(not result["ok"]))
            labels.append(row)
        return dict(
            **meta,
            selected=len(selected),
            traced=len(prior),
            priorHead=evidence["head"],
            trialHead=target["head"],
            compiler=evidence["compilerHash"],
            seconds=round(elapsed, 3),
            rows=labels,
        )


def observations(evidence, prior):
    result = []
    distances = {c["target"]: c["graphDistance"] for c in evidence["change"]["candidates"]}
    for path, name in prior:
        target = path + "#" + name
        (trace,) = [t for t in evidence["traces"] if t["target"] == target]
        result.append(dict(file=path, name=name, trace=trace, distance=distances[target]))
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo", type=Path)
    p.add_argument("cli", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--forward", action="store_true", help="run unmodified parents then children on unchanged tests"
    )
    p.add_argument("--workers", type=int, default=1, help="parallel, isolated package roots")
    args = p.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    if not subprocess.check_output(["blood", "--version"], text=True).startswith("blood 0.0.30 "):
        raise SystemExit("Blood 0.0.30 required")

    def collect(meta):
        path = args.output / (meta["rev"] + ".json")
        if path.exists():
            if json.loads(path.read_text()).get("forward", False) != args.forward:
                raise ValueError("use separate directories for each direction")
            return
        begin = time.monotonic()
        try:
            record = replay(args.repo, meta, args.cli.resolve(), args.forward)
        except (ValueError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
            record = dict(
                **meta, rows=[], excluded=str(e)[:120] if type(e) is ValueError else type(e).__name__
            )
        record["forward"] = args.forward
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(record))
        temp.replace(path)
        print(
            meta["rev"][:8],
            meta["package"],
            record.get("excluded", "ok"),
            len(record["rows"]),
            sum(r["y"] for r in record["rows"]),
            round(time.monotonic() - begin, 2),
            flush=True,
        )

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(collect, candidates(args.repo)))


if __name__ == "__main__":
    main()
