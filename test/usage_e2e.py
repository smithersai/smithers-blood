"""Exercise installed help without a workspace, state database or provider."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def invoke(*args, success=False):
    result = subprocess.run([binary, *args], cwd=home, capture_output=True, text=True,
                            env={**os.environ, "HOME": home, "XDG_CONFIG_HOME": home,
                                 "XDG_DATA_HOME": home, "XDG_STATE_HOME": home},
                            stdin=subprocess.DEVNULL, timeout=15)
    assert result.returncode == (0 if success else 2), (args, result)
    if success:
        assert not result.stderr, result
        return result.stdout
    assert not result.stdout, result
    return result.stderr


def forms(text):
    assert text.startswith("Usage: smithers-blood ") and text.endswith("\n")
    rows = []
    for n, line in enumerate(text.splitlines()):
        prefix = ("Usage: " if not n else "       ") + "smithers-blood "
        assert line.startswith(prefix), line
        rows.append(line[len(prefix):])
    assert len(rows) == len(set(rows)), rows
    return rows


with tempfile.TemporaryDirectory() as home:
    usage = invoke()
    rows = forms(usage)
    for args in [("--help",), ("-h",)]:
        assert invoke(*args, success=True) == usage
    for args in [("unknown",), ("--help", "extra"), ("plan", "unknown"), ("-h", "--json")]:
        assert invoke(*args) == usage

    public = set("""
        agent-session artifacts attempts catalog code-mode codemode control database deferred harness human-task
        integration jj journal keys ls migrate model permission plan retry rounds runs step-cache time-travel
        workflow-child-submit workflow-drain workflow-example workflow-next-wake workflow-ready
        workflow-submit workflow-watch
    """.split())
    assert {row.split()[0] for row in rows} == public
    for command in ["attempts", "runs", "journal", "step-cache", "agent-session", "code-mode"]:
        assert [row for row in rows if row.startswith(command + " ")] == forms(invoke(command)), command

    for command, verbs in {
        "plan": "admit append compile diff elaborate get record rehearse verify workflow",
        "migrate": "--plan --notice",
        "model": "frames transcript anthropic anthropic-request anthropic-send anthropic-complete cell",
        "harness": "detect models model-spec",
        "control": "health incarnation run-status summary cancel",
        "jj": "root status snapshot restore",
        "integration": "error signal parse-signal event failure",
        "human-task": "validate validate-schema answer",
    }.items():
        advertised = [v for row in rows if row.startswith(command + " ") for v in row.split()[1].split("|")]
        assert sorted(advertised) == sorted(verbs.split()), (command, advertised)

    assert "runs get ID --state PATH --json [--snapshot]" in rows
    assert "workflow-child-submit STATE OBSERVATIONS < definition.json" in rows
    assert "workflow-example STATE OBSERVATIONS [--pause] < workflow.json" in rows
    assert not list(Path(home).iterdir())

print(f"Verified {len(rows)} distinct usage forms across {len(public)} public commands.")
