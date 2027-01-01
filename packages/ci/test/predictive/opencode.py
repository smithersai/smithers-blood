"""Offline scope comparison on two fixed OpenCode revisions.

python3 packages/ci/test/predictive/opencode.py /path/to/opencode /path/to/smithers /path/to/smithers-ci
The two source trees can be read-only. Only the supplied CLI and the digest-pinned
Smithers selectors run. OpenCode contributes paths and manifest text as data.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from shutil import which
from subprocess import DEVNULL, PIPE, run
from tempfile import TemporaryDirectory


REVISIONS = [
    (77775, "025b02e3367c01a4de32f6bcf8242af75e1123e2", "89dabb2182e3c1d0c6db460d43a7e27b9a978121"),
    (77922, "773da6773e0afe1ce06f5c46f338efd1a74a910d", "36d27782012a437743087f1b07b4b54719802967"),
]
PIN = "ef605cd073b22db0fbc68ac7dff7d3cc7aedf911"
ANALYSIS = "packages/smithers/build/targets/src/internal/analysis/"
SOURCES = [
    (ANALYSIS + "Paths.ts", "b4c9de1752d54cf255445aaf8ac957d446ff65b964789b3c59b641cc66773666",
     "export const matchesPattern =", "\n/**"),
    (ANALYSIS + "Graph.ts", "791607d4988323c5995261256bcc882c7e560dbb16160bbdbf09edecad71eeb7",
     "export const expandGlobBraces =", "// A project can"),
    ("packages/ci/src/predictive/WorkspaceChecks.ts", "998a168127ca94364f7a638c03d403a5a156758155f4357f5d866209951b7dcf",
     "export type WorkspaceCheckSelection", None),
]
# Illustrative independent checks. These exclusions never apply to typecheck.
POLICIES = {
    "typecheck": {"mode": "packages", "script": "typecheck", "exclude": []},
    "typescriptFiles": {
        "mode": "files", "include": ["**/*.{ts,tsx,mts,cts}"], "exclude": ["**/*.{md,blood}"],
        "invalidate": ["**/.editorconfig", "**/.oxlintrc.json", "**/eslint.config.*"],
    },
    "bloodFiles": {
        "mode": "files", "include": ["**/*.blood"], "exclude": ["**/*.{md,ts,tsx,mts,cts}"],
        "invalidate": ["**/.editorconfig", "**/workspace.blood", "**/package.blood", "**/package.lock"],
    },
}
LIMITS = {"inputBytes": 8 * 1024 * 1024, "changedTimesGlobs": 128 * 1024 * 1024}
ENV = {"PATH": os.environ.get("PATH", os.defpath), "LANG": "en_US.UTF-8"}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    env = dict(ENV, GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    result = run(["git", "--no-pager", "--no-replace-objects", "-C", repo,
                  "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                  "-c", "protocol.allow=never", *args], env=env, stdin=DEVNULL,
                 stdout=PIPE, stderr=DEVNULL, timeout=30)
    require(result.returncode == 0, "Missing pinned Git object or unreadable local repository")
    return result.stdout


def collect(repo, pr, commit, base):
    # Read the real first parent, even when a shallow boundary hides commit^1.
    header = git(repo, "cat-file", "commit", commit).partition(b"\n\n")[0].splitlines()
    tree = header[0].split()[1].decode("ascii")
    parents = [line.split()[1].decode("ascii") for line in header if line.startswith(b"parent ")]
    require(parents and parents[0] == base, "Pinned first parent does not match")
    changed = git(repo, "diff-tree", "--no-ext-diff", "--no-textconv", "--no-renames",
                  "--name-only", "-r", "-z", base, commit).decode("utf-8").split("\0")
    paths, manifests = [], {}
    for item in git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if not item:
            continue
        fields, path = item.split(b"\t", 1)
        mode, kind, oid = fields.split()
        name = path.decode("utf-8")
        manifest = name == "package.json" or name.endswith("/package.json")
        if mode not in (b"100644", b"100755") or kind != b"blob":
            require(not manifest, "A package manifest is not a regular tracked file")
            continue
        paths.append(name)
        if manifest:
            manifests[name] = git(repo, "show", "--no-ext-diff", "--no-textconv", oid.decode("ascii")).decode("utf-8")
    require("package.json" in manifests and changed[-1] == "", "Incomplete pinned snapshot")
    return {"pr": pr, "commit": commit, "base": base, "tree": tree, "changed": sorted(changed[:-1]),
            "paths": sorted(paths), "manifests": manifests}


def driver(smithers):
    # As in reference.ts, evaluate only the pinned standalone selector functions.
    # No module resolution, repository configuration, or OpenCode text enters JS.
    parts = []
    for name, digest, start, end in SOURCES:
        raw = (smithers / name).read_bytes()
        require(sha(raw) == digest, "Expected Smithers " + PIN + " for " + name)
        text = raw.decode("utf-8")
        begin = text.index(start)
        parts.append(text[begin:text.index(end, begin) if end else None])
    return """const code = new Bun.Transpiler({loader:"ts"}).transformSync(%s)
const ref = await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"))
const {mode,input} = await Bun.stdin.json()
const result = mode === "packages"
  ? ref.selectWorkspaceChecks({...input,files:new Map(Object.entries(input.files))})
  : ref.selectCheckFiles({...input,files:new Set(input.files)})
console.log(JSON.stringify(result))
""" % json.dumps("\n".join(parts))


def invoke(args, data, directory):
    env = dict(ENV, HOME=directory.parent, TMPDIR=directory.parent, BUN_RUNTIME_TRANSPILER_CACHE_PATH="0")
    result = run(args, input=data, cwd=directory, env=env, stdout=PIPE, stderr=PIPE, timeout=30)
    require(result.returncode == 0 and not result.stderr, "Selector failed or wrote diagnostics")
    return result.stdout


def weight(items):
    return sum(len(item.encode("utf-8")) + 1 for item in items)


def compare(snapshot, binary, oracle, directory):
    report = {k: snapshot[k] for k in ("pr", "commit", "base", "tree", "changed")}
    for key in ("paths", "manifests"):
        report[key] = {"count": len(snapshot[key]), "sha256": sha(encode(snapshot[key]))}
    report["checks"] = {}
    for label, config in POLICIES.items():
        options = config.copy()
        mode = options.pop("mode")
        glob_weight = sum(weight(options.get(k, [])) for k in ("include", "invalidate", "exclude"))
        product = weight(snapshot["changed"]) * glob_weight
        options.update(files=snapshot["manifests" if mode == "packages" else "paths"], changed=snapshot["changed"])
        raw = encode(options)
        require(len(raw) <= LIMITS["inputBytes"] and product <= LIMITS["changedTimesGlobs"],
                "This case would trigger a CLI resource limit")
        native = invoke([binary, "predictive", mode], raw, directory)
        expected = invoke(oracle, encode({"mode": mode, "input": options}), directory)
        require(native == expected, "Selector mismatch for " + str(snapshot["pr"]) + " " + label)
        result = json.loads(native)
        scope = result.get("scope")
        require(result in [{"scope": "all"}, {"scope": "skip"}] or
                (scope == mode and set(result) == {"scope", scope} and result[scope] and
                 all(isinstance(s, str) for s in result[scope])), "Unexpected selector shape")
        report["checks"][label] = {"inputSha256": sha(raw), "inputBytes": len(raw),
                                   "changedTimesGlobs": product, "selection": result, "byteEqual": True}
    # Concrete expectations prevent two empty snapshots from passing together.
    selections = {k: v["selection"] for k, v in report["checks"].items()}
    require(len(report["changed"]) == 3 and len(snapshot["manifests"]) == 41, "Incomplete revision")
    if report["pr"] == 77775:
        require(len(selections["typecheck"].get("packages", [])) == 17 and
                selections["typescriptFiles"].get("files") == report["changed"] and
                selections["bloodFiles"] == {"scope": "skip"}, "Unexpected #77775 scopes")
    else:
        require(selections["typecheck"] == {"scope": "all"} and
                selections["typescriptFiles"] == {"scope": "skip"} and
                selections["bloodFiles"].get("files") == [
                    "packages/ai-blood/src/video.blood", "packages/ai-blood/src/video_tests.blood"
                ], "Unexpected #77922 scopes")
    return report


def evaluate(snapshots, smithers, binary):
    require([(s["pr"], s["commit"], s["base"]) for s in snapshots] == REVISIONS, "Unexpected revisions")
    binary = binary.resolve(strict=True)
    oracle = [which("bun") or "bun", "--no-install", "-e", driver(smithers)]
    with TemporaryDirectory(prefix="scope-check-") as private:
        directory = Path(private) / "empty"
        directory.mkdir()
        results = [compare(s, binary, oracle, directory) for s in snapshots]
        require(not list(directory.iterdir()), "Selector left files behind")
    return {
        "advisory": True, "repositoryChecksRun": 0, "repository": "anomalyco/opencode",
        "selectionComparisons": len(results) * len(POLICIES),
        "reference": {"repository": "smithersai/smithers", "commit": PIN,
                      "sources": {name: digest for name, digest, *_ in SOURCES}},
        "binarySha256": sha(binary.read_bytes()), "limits": LIMITS, "policies": POLICIES,
        "inputs": ("First-parent diff without rename detection. Files mode uses sorted regular paths. "
                   "Packages mode maps every package.json path to its text from the commit tree."),
        "encoding": "SHA-256 of compact UTF-8 JSON with sorted object keys. Weight sums 1 + UTF-8 bytes per string.",
        "revisions": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("opencode", "smithers", "binary"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    samples = [collect(args.opencode, *revision) for revision in REVISIONS]
    print(encode(evaluate(samples, args.smithers, args.binary)).decode("utf-8"))
