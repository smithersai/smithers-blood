"""Black-box paired execution with local Git worktrees and real, offline Bun tests."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

cli = Path(sys.argv[1]).resolve(strict=True)
script = "bun test src --timeout 5000 --only-failures"
private = "RAW-FIXTURE-ONLY"
edited = "packages/updated"
primary = ",".join((edited, "packages/shared", "packages/cleared", "packages/added"))

with TemporaryDirectory(prefix="opencode-direct-") as temp:
    root = Path(temp).resolve()
    home, repo, parent = root / "home", root / "merge checkout", root / "parent 雪"
    marker = root / "executions.jsonl"
    home.mkdir()
    repo.mkdir()
    env = {
        "PATH": os.environ["PATH"], "LANG": "C", "HOME": str(home), "TMPDIR": str(root),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
        "DIRECT_PARENT_ONLY": private,
    }

    def git(*args, cwd=repo):
        return subprocess.check_output(
            ["git", "-c", "user.name=Local Fixture", "-c", "user.email=ci@example.invalid",
             "-c", "core.hooksPath=/dev/null", *args],
            cwd=cwd, env=env, encoding="utf-8", timeout=20,
        ).strip()

    def write(path, source):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def manifest(project, command):
        write(repo / project / "package.json", json.dumps({"scripts": {"test": command}}))

    git("init", "-q", "--template=", "--object-format=sha1", "-b", "main")
    # The log lives outside both checkouts. A premature launch is visible even
    # if the command subsequently refuses to emit a receipt.
    trace = f"""
import {{ appendFileSync }} from "node:fs";
function record(phase) {{
  appendFileSync({json.dumps(str(marker))}, JSON.stringify([process.cwd(), import.meta.file, phase]) + "\\n");
}}
record("start");
console.error("{private}");
if (process.env.DIRECT_PARENT_ONLY || process.env.NO_COLOR !== "1" || process.env.CI !== "true")
  throw Error("{private}");
"""

    def package(name, *, ok=True, command=script, file="case.test.ts", body=None):
        project = "packages/" + name
        manifest(project, command)
        write(repo / project / "flag.json", json.dumps({"ok": ok}))
        if body is None:
            body = f'test("{private} {name}", async () => expect((await Bun.file("flag.json").json()).ok).toBe(true));'
        setup = 'import { afterAll, test, expect } from "bun:test"; afterAll(() => record("finish"));'
        write(repo / project / "src" / file, trace + setup + body)

    package("updated", file="basic case 雪.test.ts")
    package("updated", file="second.test.ts")
    write(repo / edited / "outside.test.ts", trace + 'throw Error("outside src");')
    package("added")
    package("cleared", ok=False)
    package("shared", ok=False)
    package("skip", body='test.skip("later", () => {});')

    package("z-tab", file="bad\tname.test.ts")
    package("z-changed")
    package("z-link", command="bun run ../../scripts/link-test.ts")
    package("z-missing", command="bun run ../../scripts/missing-test.ts")
    package("z-escape", command="bun run ../../../test.ts")
    manifest("packages/z-new", script)
    write(root / "test.ts", trace)
    write(repo / "scripts/missing-test.ts", trace)
    (repo / "scripts/link-test.ts").symlink_to("test.ts")
    # A checked-in wrapper forwards argv without a shell and sends the real
    # Bun footer to stdout. Save the arguments independently of the receipt.
    wrapper = "bun run ../../scripts/test.ts --timeout=5000"
    argv = root / "argv.jsonl"
    package("wrapped", command=wrapper, file="literal argument.test.ts")
    write(repo / "scripts/test.ts", f"""
import {{ appendFileSync }} from "node:fs";
const args = process.argv.slice(2);
appendFileSync({json.dumps(str(argv))}, JSON.stringify(args) + "\\n");
const child = Bun.spawnSync([process.execPath, "test", ...args]);
// Unrelated lines can contain both substrings without a second footer.
console.error("Ran a wrapper");
console.error("checking across projects");
process.stdout.write(child.stderr);
process.exitCode = child.exitCode;
""")
    package("ambiguous", body='test("two summaries", () => console.log("Ran 1 test across 1 file. [1ms]"));')
    package("oversize", body='test("long log", () => console.log("x".repeat(3 * 1024 * 1024)));')
    package("invalid-utf8", body="""
import {writeSync} from "node:fs";
test("bytes", () => { writeSync(1, Uint8Array.of(255)); });""")
    package("bad-log", command="bun run ../../scripts/short-test.ts")
    write(repo / "scripts/short-test.ts", trace + 'console.log(" 1 pass\\n 0 fail");')
    for name in ("writes", "writes-late"):
        package(name, ok=name == "writes", body="""
test("writes", async () => {
  if ((await Bun.file("flag.json").json()).ok) await Bun.write("generated", "local");
});""")

    git("add", ".")
    git("commit", "-qm", "first parent")
    base = git("rev-parse", "HEAD")
    git("switch", "-qc", "topic")
    for file in (repo / edited / "src").glob("*.ts"):
        write(file, file.read_text(encoding="utf-8") + "\n// edited\n")
    write(repo / "packages/added/flag.json", '{"ok":false}')
    write(repo / "packages/cleared/flag.json", '{"ok":true}')
    write(repo / "packages/writes-late/flag.json", '{"ok":true}')
    manifest("packages/z-changed", script.replace(" src", ""))  # Same argv, different script.
    package("z-new")
    (repo / "scripts/missing-test.ts").unlink()
    git("add", ".")
    git("commit", "-qm", "topic")
    git("switch", "-q", "main")
    git("merge", "--no-ff", "-qm", "local merge", "topic")
    commit = git("rev-parse", "HEAD")
    assert git("rev-parse", "HEAD^1") == base
    git("worktree", "add", "--quiet", "--detach", str(parent), base)

    def invoke(*args, code=0, pair=None, cwd=repo, **settings):
        marker.unlink(missing_ok=True)
        result = subprocess.run(
            [cli, "opencode", "compare", *args], cwd=cwd, env={**env, **settings},
            input=json.dumps(pair) if pair else "", encoding="utf-8", capture_output=True, timeout=30,
        )
        assert private not in result.stdout and private not in result.stderr, args
        assert result.returncode == code, (args, result.returncode, result.stderr[:500])
        if code == 2:
            assert not result.stdout and result.stderr, args
            return
        return json.loads(result.stdout)

    def events():
        return [json.loads(line) for line in marker.read_text(encoding="utf-8").splitlines()]

    def starts():
        return [[cwd, file] for cwd, file, action in events() if action == "start"]

    def options(targets, threshold=1):
        return ("--parent", str(parent), "--threshold", str(threshold),
                "--at-ms", "1767225600000", "--targets", targets)

    def batch(phase, name, *files, command=script):
        return dict(phase=phase, project="packages/" + name, script=command,
                    files=["./src/" + f for f in files or ("case.test.ts",)])

    def schedule(targets, batches, threshold=1, extra=(), **settings):
        result = invoke("plan", *options(targets, threshold), *extra, **settings)
        assert not marker.exists()
        assert result == dict(
            schema="smithers.opencode.schedule.v1", base=base, commit=commit, batches=batches,
            selected=sum(len(b["files"]) for b in batches if b["phase"] == "selected"),
            files=sum(len(b["files"]) for b in batches),
        ), result
        return result

    def run(targets, batches, code, threshold=1, extra=()):
        plan = schedule(targets, batches, threshold, extra)
        pair = invoke("run", *options(targets, threshold), *extra, code=code)
        assert pair["schema"] == "smithers.opencode.pair.v1"
        assert pair["base"] == base and pair["commit"] == commit
        assert pair["runtime"] == "Bun " + bun_version
        assert [{k: b[k] for k in ("phase", "project", "files", "script")} for b in pair["batches"]] == batches
        # Bun can choose the file order inside a batch. All its tests must
        # finish before the next batch starts, across both checkouts.
        observed = events()
        for side in (parent, repo):
            for b in batches:
                expected = [[str(side / b["project"]), Path(file).name, action]
                            for file in b["files"] for action in ("start", "finish")]
                assert sorted(observed[:len(expected)]) == sorted(expected), observed
                del observed[:len(expected)]
        assert not observed, observed
        report = invoke(pair=pair, code=code)
        assert report["pair"] == pair and report["exitCode"] == code and report.get("safeHead") is None
        assert report["files"] == plan["files"] and report["selected"] == plan["selected"]
        return report

    def reject(*args, **settings):
        invoke(*args, code=2, **settings)
        assert not marker.exists(), ("launched during preflight", args, events())

    # The invalid project sorts after a runnable selection. Check both modes
    # to ensure a bad final audit cannot leave a partial observation.
    for name in ("z-tab", "z-changed", "z-link", "z-missing", "z-escape", "z-new"):
        for mode in ("run", "plan"):
            reject(mode, *options(edited + ",packages/" + name))

    for mode in ("plan", "run"):
        help_text = subprocess.check_output([cli, "opencode", "compare", mode, "--help"],
                                            cwd=repo, env=env, text=True, timeout=10)
        assert "--parent DIR" in help_text and "Only run executes Bun" in help_text
    bun_version = subprocess.check_output(["bun", "--version"], cwd=repo, env=env, text=True).strip()
    selected = batch("selected", "updated", "basic case 雪.test.ts", "second.test.ts")
    audit = [batch("audit", name) for name in ("added", "cleared", "shared")]
    batches = [selected, *audit]
    report = run(primary, batches, 1)
    assert [m["outcome"] for m in report["matches"]] == ["passed", "added", "cleared", "shared"]
    assert report["merge"]["falseGreen"] is True and report["parent"]["falseGreen"] is True
    for index, outcome in enumerate(("added", "cleared", "shared"), 1):
        digest = sha256(f"{private} {outcome}".encode()).hexdigest()
        assert report[outcome] == 1 and report["matches"][index][outcome] == [digest]
    for side, failures in (("parent", {"cleared", "shared"}), ("merge", {"added", "shared"})):
        for b in report["pair"]["batches"]:
            row = b[side]
            name = Path(b["project"]).name
            failed = int(name in failures)
            assert row["exitCode"] == row["failed"] == failed and row["passed"] == len(b["files"]) - failed
            assert row["skipped"] == row["errors"] == row["snapshots"] == 0 and row["diagnostics"] == []
            assert row["assertions"] == len(b["files"]) and row["elapsedMs"] >= 0
            assert row["failures"] == ([sha256(f"{private} {name}".encode()).hexdigest()] if failed else [])

    # Splitting is explicit, deterministic and symmetric. No selected
    # file ever moves into an audit batch when a group is subdivided.
    for mode in ("plan", "run"):
        for cap in ("0", "-1", "01", "1.5", "100001", "9" * 32):
            reject(mode, *options(primary), "--batch-files", cap)
        reject(mode, *options(primary), "--batch-files", "1", "--batch-files", "2")
        reject(mode, *options(edited + ",packages/z-new"), "--batch-files", "1")
    for cap in ("2", "100000"):
        schedule(primary, batches, extra=("--batch-files", cap))
    smaller = [dict(selected, files=[f]) for f in selected["files"]]
    split = run(primary, [*smaller, *audit], 1, extra=("--batch-files", "1"))
    for key in ("files", "selected", "shared", "added", "cleared"):
        assert split[key] == report[key]
    assert split["merge"]["falseGreen"] is True and split["parent"]["falseGreen"] is True

    complete = run(edited + ",packages/cleared", [selected, audit[1]], 0)
    assert complete["merge"]["falseGreen"] is False and complete["parent"]["falseGreen"] is True
    partial = run(edited + ",packages/skip", [selected, batch("audit", "skip")], 3)
    assert partial["merge"]["skipped"] == partial["merge"]["emptyBatches"] == 1
    assert partial["merge"].get("falseGreen") is None and partial["matches"][1]["outcome"] == "incomplete"
    # An incomplete batch cannot mask a merge failure.
    all_batches = [dict(b, phase="selected") for b in audit] + [batch("selected", "skip"), selected]
    full = run(primary + ",packages/skip", all_batches, 1, threshold=0)
    assert full["merge"]["selectedFailed"] and full["merge"]["emptyBatches"] == 1
    schedule(primary + ",packages/skip", all_batches, SMITHERS_PREDICTIVE_CI="off")

    wrapped = run("packages/wrapped", [
        batch("audit", "wrapped", "literal argument.test.ts", command=wrapper)
    ], 0)
    assert wrapped["selected"] == 0
    assert [json.loads(line) for line in argv.read_text().splitlines()] == [
        ["--timeout=5000", "./src/literal argument.test.ts"]
    ] * 2

    # Planning works even when Bun is unavailable. Explicit model input must
    # reproduce the default schedule. Execution without Bun is a hard error.
    tools = root / "git-only"
    tools.mkdir()
    (tools / "git").symlink_to(shutil.which("git"))
    model = cli.with_name("opencode-model.json")
    expected = schedule(primary, batches)
    assert invoke("plan", *options(primary), "--model", str(model), PATH=str(tools)) == expected
    assert not marker.exists()
    reject("run", *options(primary), PATH=str(tools))

    for name in ("ambiguous", "oversize", "bad-log", "invalid-utf8"):
        invoke("run", *options(edited + ",packages/" + name), code=2)
        launched = starts()
        assert len(launched) == 3 and launched[-1][0] == str(parent / "packages" / name), launched
        assert all(Path(cwd).is_relative_to(parent) for cwd, _ in launched)

    # Bad or ambiguous inputs, including selector flags that could silently
    # expand the scope of a run.
    reject("run", "--targets", edited)
    reject("plan", "--parent")
    reject("run", "--parent", "", "--targets", edited)
    reject("run", "--parent", "--targets", edited)
    for path in (root / "absent", home, repo, parent / edited):
        reject("run", "--parent", str(path), "--targets", edited)
    for extra in (
        ("--parent", str(parent)), ("--base", "HEAD"), ("--audit",), ("--run",), ("extra",),
        ("--targets", edited), ("--threshold", "0", "--threshold", "1"),
        ("--model", str(repo / edited / "flag.json")),
    ):
        reject("run", "--parent", str(parent), "--targets", edited, *extra)
    for targets in (edited + ",", "../packages/updated", "packages/absent"):
        reject("run", "--parent", str(parent), "--targets", targets)
    for flag, values in (("--threshold", ("-1", "1.1", "NaN")), ("--at-ms", ("-1", "1.5", "9007199254740992"))):
        for value in values:
            reject("run", "--parent", str(parent), "--targets", edited, flag, value)

    reject("run", *options(primary), cwd=repo / edited)
    # The topic commit has the exact same tree as HEAD. It is still not HEAD^1.
    assert git("rev-parse", "HEAD^{tree}") == git("rev-parse", "topic^{tree}")
    git("checkout", "-q", "--detach", "topic", cwd=parent)
    reject("run", *options(primary))
    git("checkout", "-q", "--detach", base, cwd=parent)
    for side in (parent, repo):
        untracked = side / "untracked"
        write(untracked, "new")
        reject("run", *options(primary))
        untracked.unlink()
        tracked = Path(edited) / "flag.json"
        write(side / tracked, '{"ok":false}')
        reject("plan", *options(primary))
        git("add", str(tracked), cwd=side)
        reject("run", *options(primary))
        git("restore", "--staged", "--worktree", str(tracked), cwd=side)
        assert not git("status", "--porcelain", cwd=side)

    # A test itself can invalidate a checkout. No merge process may be
    # launched once the first side is dirty.
    for project, sides in (("packages/writes", [parent]), ("packages/writes-late", [parent, repo])):
        invoke("run", *options(project), code=2)
        assert starts() == [[str(side / project), "case.test.ts"] for side in sides]
        (sides[-1] / project / "generated").unlink()
        assert all(not git("status", "--porcelain", cwd=side) for side in (parent, repo))
    assert not (repo / ".git/smithers-ci/predictive").exists()

print("OpenCode paired plan/run passed real Git and Bun comparisons, preflight, malformed logs and execution ordering.")
