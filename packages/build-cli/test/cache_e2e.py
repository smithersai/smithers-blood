"""Run the Blood build CLI against fresh isolated, trusted Bun fixture pairs."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

NAMES = ["activity-calendar", "artifact", "base64", "binary", "encode",
         "session-mention", "session-turn", "text-boundary"]
BEFORE = "cc6477af9d56be09fa2ed9e75b2fe8e1098ba010"
AFTER = "aa82fe3b6da417291bfcbc1e4934a34e12d78f83"


def read_source(name, suffix, after):
    path = f"packages/util/src/{name}{suffix}"
    if args.opencode:
        spec = f"{AFTER if after else BEFORE}:{path}"
        def git(*params):
            return subprocess.check_output(["git", "-C", args.opencode, *params])
        oid = git("rev-parse", "--verify", spec).strip()
        content = git("cat-file", "blob", oid)
    elif args.snapshots:
        item = json.loads((args.snapshots / ("after.json" if after else "before.json")).read_text())[path]
        oid, content = item["oid"].encode(), item["text"].encode()
    else:
        value = 2 if name == "session-turn" and after else 1
        if suffix == ".ts":
            return f"export const value = {value}\n".encode()
        return (f'import {{ expect, test }} from "bun:test"\n'
                f'import {{ value }} from "./{name}.js"\n'
                f'test("{name}", () => expect(value).toBe({value}))\n').encode()
    assert subprocess.check_output(["git", "hash-object", "--stdin"], input=content).strip() == oid
    return content


def command(*options, code=0, temp=None):
    result = subprocess.run([binary, "check", "--json", "--jobs", "1", *options],
                            capture_output=True, cwd=repo, timeout=60, text=True,
                            env=None if temp is None else {**os.environ, "TMPDIR": str(temp)})
    assert result.returncode == code, (result.returncode, options, result.stdout, result.stderr)
    if code == 2:
        assert not result.stdout and result.stderr
        return
    return json.loads(result.stdout)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("binary", type=Path)
source = parser.add_mutually_exclusive_group()
source.add_argument("--opencode", type=Path, help="trusted local Git checkout containing both commits")
source.add_argument("--snapshots", type=Path, help="trusted directory containing before.json and after.json")
args = parser.parse_args()
binary = args.binary.resolve(strict=True)

with TemporaryDirectory(prefix="smithers-bun-proof-") as sandbox:
    repo = Path(sandbox) / "checkout"
    src = repo / "packages/util/src"
    src.mkdir(parents=True)
    cache = Path(sandbox) / "cache"
    flags = ["--cache-dir", cache]
    # An undeclared preload or test would make even the cold control red.
    (repo / "bunfig.toml").write_text('[test]\npreload = ["./unexpected.ts"]\n')
    (repo / "unexpected.ts").write_text('throw Error("undeclared preload")')
    (repo / "PACKAGE.ts").write_text('throw Error("never import repository declarations")')
    (repo / "WORKSPACE.blood").write_text("not compiler input")
    (repo / "other.test.ts").write_text('throw Error("unexpected test")')
    for stage in ["cold", "changed", "regression", "restored"]:
        for name in NAMES:
            for suffix in [".ts", ".test.ts"]:
                after = stage != "cold" and (stage != "regression" or suffix != ".ts")
                (src / (name + suffix)).write_bytes(read_source(name, suffix, after))
        if stage == "cold":
            plan = command(*flags)
            assert not cache.exists()
            assert len(plan["targets"]) == 8
            assert all(len(row["key"]) == 64 for row in plan["targets"])
        receipt = command("--run", *flags, code=int(stage == "regression"))
        assert receipt["ok"] == (stage != "regression")
        assert receipt["cacheEnabled"] and not receipt["stale"]
        assert len(receipt["results"]) == 8 and len(set(row["label"] for row in receipt["results"])) == 8
        for row in receipt["results"]:
            want = "ran" if stage == "cold" else "hit"
            if row["label"] == "//:sessionTurn" and stage in ("changed", "regression"):
                want = "failed" if stage == "regression" else "ran"
            assert row["status"] == want, (stage, row)
        print(stage, receipt["counts"])
        if stage == "regression":
            # A second request must execute the failed target again.
            retry = command("--run", *flags, code=1)
            assert retry["counts"]["failed"] == 1 and retry["counts"]["hit"] == 7

    key = receipt["results"][0]["key"]
    entry, = cache.glob(f"*/{key}.json")
    entry.write_text('{"status":"predicted","verdict":"pass"}')
    assert command("--run", *flags)["counts"]["ran"] == 1
    assert command("--run", "--no-cache")["counts"]["ran"] == 8
    command("--run", "--cache-dir", repo / ".flows", code=2)
    source = src / "binary.ts"
    outside = Path(sandbox) / "outside"
    source.rename(outside)
    source.symlink_to(outside)
    command("--run", *flags, code=2)
    print("Rejected predicted evidence, in-tree cache and symlinked input.")

    # Bun follows node_modules up from the staged file, even with auto-install
    # disabled. Change only that external module between otherwise equal runs.
    source.unlink()
    outside.rename(source)
    ambient = Path(sandbox) / "ambient"
    staging = ambient / "tmp"
    staging.mkdir(parents=True)
    module = ambient / "node_modules" / "fixture-util"
    module.mkdir(parents=True)
    (module / "package.json").write_text('{"name":"fixture-util","version":"1.0.0","main":"index.js"}')
    program = ('import { expect, test } from "bun:test"\n'
               'import { value } from "fixture-util"\n'
               'test("external value", () => expect(value).toBe(1))\n')
    (src / "binary.test.ts").write_text(program)
    (staging / "control.test.ts").write_text(program)
    entries = {p: p.read_bytes() for p in cache.glob("*/*.json")}
    for value in (1, 2):
        (module / "index.js").write_text(f"exports.value = {value}\n")
        control = subprocess.run(["bun", "--no-install", "--no-env-file", "test", "./control.test.ts"],
                                 cwd=staging, capture_output=True, timeout=30,
                                 env={"PATH": os.environ["PATH"], "HOME": str(staging), "TMPDIR": str(staging)})
        assert control.returncode == value - 1, control.stderr
        receipt = command("--run", *flags, temp=staging, code=control.returncode)
        assert not receipt["cacheEnabled"] and "node_modules" in receipt["cacheDisabledReason"]
        assert receipt["counts"]["hit"] == 0 and receipt["counts"]["failed"] == value - 1
        assert receipt["counts"]["ran"] == len(NAMES) - control.returncode
    assert {p: p.read_bytes() for p in cache.glob("*/*.json")} == entries
    assert command("--run", "--no-cache", temp=staging, code=1)["counts"]["failed"] == 1
    preview = command(*flags, temp=staging)
    assert "node_modules" in preview["cacheDisabledReason"]
    assert not any(row["cacheable"] for row in preview["targets"])
    print("Untracked ancestor dependency matched direct Bun before and after mutation, without cache reads or writes.")

    # A new lookup file can appear after cache admission. The test runs in a
    # fresh sandbox whose parent is the dedicated staging directory below.
    late = Path(sandbox) / "late"
    late.mkdir()
    (src / "binary.test.ts").write_text(
        'import {test} from "bun:test"\n'
        'import {writeFileSync} from "node:fs"\n'
        'test("late config", () => writeFileSync("../tsconfig.json", "{}"))\n'
    )
    stale = command("--run", *flags, temp=late, code=1)
    assert (late / "tsconfig.json").exists()
    assert stale["stale"] and not stale["ok"] and stale["counts"]["failed"] == 0
    assert stale["counts"]["hit"] == 7 and stale["counts"]["ran"] == 1
    assert "tsconfig.json" in stale["cacheDisabledReason"]
    assert {p: p.read_bytes() for p in cache.glob("*/*.json")} == entries
    print("Rejected publication after an ancestor configuration appeared during a test.")
