"""Exercise two trusted installations against an inert local repository.

Supply the default ci.main binary. The configured variant is built offline in
a private copy of the Blood sources, with only synthetic tools on its path.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]


def configure(root, tools):
    source = root / "private-build"
    source.mkdir()
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "dist")
                   and Path(base) / d != root]
        folder = source / Path(base).relative_to(ROOT)
        for file in files:
            if file.endswith(".blood") or file == "package.lock":
                folder.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(Path(base) / file, folder / file)
    policy = source / "packages/ci/src/TOOLS.config.blood"
    original = policy.read_text()
    assert original.count("{ .None }") == 1 and all(ch not in str(tools) for ch in '"\\$\n\r')
    policy.write_text(original.replace("{ .None }", '{ .Some(["' + str(tools) + '"]) }'))
    target = root / "configured"
    subprocess.run(["blood", "build", "--dev", "--offline", "--frozen", "ci.main", "-o", target],
                   cwd=source, timeout=600, check=True)
    return target


def exercise(root, binary, tools, active):
    name = "configured" if active else "default"
    checkout = root / f"checkout-{name}"
    checkout.mkdir()
    state = root / f"state-{name}"
    ambient = root / f"ambient-{name}"
    ambient.mkdir()
    env = {
        "PATH": f"{ambient}:/usr/bin:/bin", "HOME": str(root), "LANG": "C",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ALLOW_PROTOCOL": "file",
        "SMITHERS_CI_STATE_DIR": str(state), "TEST_SHOULD_NOT_REACH_PROBES": "sentinel",
    }

    def git(*args):
        return subprocess.check_output(
            ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Fixture",
             "-c", "user.email=fixture@example.invalid", *args], cwd=checkout, env=env,
            timeout=20, text=True).strip()

    def run(*args):
        result = subprocess.run([binary, *args, "--json"], cwd=checkout, env=env, input=b"",
                                timeout=30, capture_output=True)
        assert result.returncode == 0, (args, result.returncode, result.stderr[:300], result.stdout[:300])
        return json.loads(result.stdout)

    def commit(label):
        (checkout / "data").write_text(label)
        git("add", ".")
        git("commit", "-qm", label)
        return git("rev-parse", "HEAD")

    def node(path, body):
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    def probe(version):
        node(tools / "node", r"""
[ "$#" = 1 ] && [ "$1" = --version ] && [ "$HOME" = "$PWD" ] || exit 1
[ "${TEST_SHOULD_NOT_REACH_PROBES-unset}" = unset ] || exit 1
printf '%s\n' "$PWD" >> "$0.seen"
""" + f"echo v{version}")

    def check_count(expected):
        log = tools / "node.seen"
        rows = log.read_text().splitlines() if log.exists() else []
        assert len(rows) == expected and len(set(rows)) == expected, rows
        for row in rows:
            folder = Path(row)
            assert folder.is_relative_to(state) and not folder.exists()
        assert not list(state.rglob("probes-*"))
        assert not (ambient / "node.seen").exists() and not (checkout / "node.seen").exists()
        assert git("status", "--porcelain") == ""

    git("init", "-q", "--template=", "--initial-branch=main")
    for path in (ambient / "node", checkout / "node"):
        node(path, 'echo unexpected >> "$0.seen"; echo v24.0.0')
    (checkout / ".nvmrc").write_text("24\n")
    (checkout / "TOOLS.config.blood").write_text("Fixture only. This is never compiled.")
    workflows = checkout / ".github/workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("""on: push
jobs:
  unit:
    runs-on: local
    steps:
      - uses: actions/setup-node@v4
        with: {node-version-file: .nvmrc}
      - run: echo unexpected > check-ran
""")
    probe("24.22.2")
    commit("first")
    tip = commit("second")
    op = run("attach", "--history", "2", "--key", "begin")
    assert op["state"] == "done" and op["oid"] == tip
    assert run("attach", "--history", "2", "--key", "begin") == op
    row, = run("inspect")["checks"]["items"]
    assert row["status"] == ("pending" if active else "blocked"), row
    assert not run("status")["safeHead"]
    run("sync", "--key", "nothing-new")
    check_count(1 if active else 0)
    probe("22.0.0")
    tip = commit("new-version")
    assert run("sync", "--key", "changed")["oid"] == tip
    row, = run("inspect")["checks"]["items"]
    assert row["status"] == "blocked" and row["reason"] == "setup_toolchain_required:actions/setup-node:node-version-file=.nvmrc", row
    assert not run("status")["safeHead"]
    check_count(2 if active else 0)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ci-tools-") as private:
        workspace = Path(private).resolve()
        tools = workspace / "tool directory"
        tools.mkdir(mode=0o700)
        exercise(workspace, Path(sys.argv[1]).resolve(), tools, False)
        exercise(workspace, configure(workspace, tools), tools, True)
    print("Verified opt-in tool paths, isolation, no-op sync and version changes across restarts.")
