"""Exercise installed harness detection against a synthetic home and probe binaries."""

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
ids = ["claude", "codex", "gemini", "kimi", "opencode", "opencode-kimi", "opencode-cerebras", "crush", "amp", "cursor-agent", "hermes", "pi"]
sentinel = "LOCAL_FIXTURE_SECRET_9812"
provider_keys = ["OPENCODE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                 "KIMI_API_KEY", "CEREBRAS_API_KEY", "OPENROUTER_API_KEY"]


def command(args, data=None, env=None, cwd=None):
    result = subprocess.run([binary, "harness", "detect", *args], input=data, env=env, cwd=cwd, capture_output=True, timeout=25)
    assert result.returncode == 0 and not result.stderr, result
    assert sentinel.encode() not in result.stdout
    harnesses = json.loads(result.stdout)
    assert [row["id"] for row in harnesses] == ids
    return {row["id"]: row for row in harnesses}


def fixture(input):
    return command(["--fixture"], json.dumps(input).encode())


def models(id, env=None, data=None, code=0):
    args = [binary, "harness", "models", id]
    if data is not None:
        args.append("--fixture")
    result = subprocess.run(args, env=env, input=None if data is None else json.dumps(data).encode(),
                            capture_output=True, timeout=20)
    assert result.returncode == code, result
    assert sentinel.encode() not in result.stdout + result.stderr
    if code == 0:
        assert not result.stderr, result
        return json.loads(result.stdout)
    assert not result.stdout, result
    return json.loads(result.stderr)


rows = fixture({"home": "relative-home", "files": ["/.claude.json", "/tools/claude"], "env": [
    {"name": "PATH", "value": ".:bin:/tools"}, {"name": "ANTHROPIC_API_KEY", "value": sentinel},
]})
assert rows["claude"]["binary"] == "/tools/claude" and rows["claude"]["status"] == "api-key"
assert rows["claude"]["account"] == {"label": "ANTHROPIC_API_KEY"}
assert rows["codex"]["status"] == "unavailable" and rows["codex"]["version"] is None
for id, expected in [("opencode-kimi", {"binary": "opencode", "flag": ["--model"]}),
                     ("codex", {"binary": "codex", "flag": ["-m"]}), ("pi", None)]:
    model = subprocess.run([binary, "harness", "model-spec", id], capture_output=True, check=True)
    assert not model.stderr and json.loads(model.stdout) == expected

rows = fixture({"home": r"C:\Home", "platform": "win32", "files": [r"C:\tools\claude.cmd", r"C:\tools\claude"],
                "env": [{"name": "Path", "value": r"relative;\currentDrive;C:\tools"}, {"name": "PathExt", "value": ".CMD;.EXE"}],
                "versions": [{"name": r"C:\tools\claude.cmd", "value": "\x1b[32mv33.5.6-test\x1b[0m"}]})
assert rows["claude"]["binary"] == r"C:\tools\claude.cmd" and rows["claude"]["version"] == "33.5.6-test"

root = "/virtual"
nvm = f"{root}/.nvm/versions/node"
big = "v1000000000000000000001.1.0"
rows = fixture({"home": root,
                "directories": [{"path": nvm, "entries": ["v19.0.0", big + "\n", big, "v1000000000000000000000.99.22"]}],
                "files": [f"{nvm}/v19.0.0/bin/codex", f"{nvm}/{big}/bin/codex"],
                "versions": [{"name": f"{nvm}/{big}/bin/codex", "value": "\x1b]0;probe\x07\u202e 6.1.20"}]})
assert rows["codex"]["binary"] == f"{nvm}/{big}/bin/codex" and rows["codex"]["version"] == "6.1.20"

with tempfile.TemporaryDirectory(prefix="blood-harness-") as scratch:
    home = Path(scratch).resolve()
    local = home / ".local" / "bin"
    local.mkdir(parents=True)
    probes = home / "probes"
    for name in {id if not id.startswith("opencode-") else "opencode" for id in ids}:
        path = local / name
        path.write_text(f"#!{sys.executable}\n" + f'''
import os, sys, time
from pathlib import Path
assert sys.argv[1:] == ['--version']
assert os.environ.get('NO_COLOR') == '1'
assert 'GITHUB_TOKEN' not in os.environ and 'ANTHROPIC_API_KEY' not in os.environ
assert all(value.startswith('/') for value in os.environ['PATH'].split(':'))
with open({str(probes)!r}, 'a') as log:
    log.write({name!r} + '\\n')
if {name!r} in ('claude', 'codex'):
    Path({str(home)!r}, {name!r} + '-probe').touch()
    peer = 'codex' if {name!r} == 'claude' else 'claude'
    limit = time.monotonic() + 1.5
    while not Path({str(home)!r}, peer + '-probe').exists():
        assert time.monotonic() < limit
        time.sleep(0.01)
print('\\x1b]0;local-probe\\x07\\u202e' + {name!r} + ' version v2.4.1-pre')
''')
        path.chmod(0o700)

    def write(rel, data):
        path = home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    payload = base64.urlsafe_b64encode(b'{"email":"codex-fixture@example.test"}').decode().rstrip("=")
    write(".codex/auth.json", {"tokens": {"id_token": f"fixture.{payload}.signature", "access_token": sentinel}})
    write(".claude.json", {"oauthAccount": {"emailAddress": "\x1b[32mhello@example.test\x1b[0m", "organizationName": "\u202eTeam"}})
    write(".local/share/opencode/auth.json", {"kimi-for-coding": {"value": sentinel}, "cerebras": [sentinel]})
    write(".gemini/oauth_creds.json", {})
    write(".gemini/google_accounts.json", {"active": "gemini-fixture@example.test"})
    write(".hermes/config.yaml", {})
    rows = command([], env={"HOME": str(home), "PATH": ".:relative:/usr/bin:/bin", "GITHUB_TOKEN": sentinel,
                            "ANTHROPIC_API_KEY": sentinel}, cwd=home)
    assert all(row["version"] == "2.4.1-pre" for row in rows.values())
    assert rows["claude"]["account"] == {"email": "hello@example.test", "label": "Team"}
    assert rows["codex"]["account"] == {"email": "codex-fixture@example.test"}
    assert rows["gemini"]["account"] == {"email": "gemini-fixture@example.test"}
    assert rows["opencode"]["account"] == {"label": "kimi-for-coding, cerebras"}
    assert rows["opencode-kimi"]["account"] == {"label": "kimi-for-coding"}
    assert rows["opencode-cerebras"]["account"] == {"label": "cerebras"}
    assert rows["hermes"]["account"] == {"label": "~/.hermes/config.yaml"}
    assert rows["pi"]["status"] == "binary-only"
    assert sorted(probes.read_text().splitlines()) == sorted(set(ids) - {"opencode-kimi", "opencode-cerebras"})

    slow_pid_file = home / "slow-pid"
    (local / "pi").write_text(f"#!{sys.executable}\n" + f"""
import os, time
from pathlib import Path
Path({str(slow_pid_file)!r}).write_text(str(os.getpid()))
time.sleep(20)
""")
    (local / "crush").write_text(f"#!{sys.executable}\n" + """
import sys
sys.stdout.write("1.2.3 " + "x" * 131072)
""")
    started = time.monotonic()
    rows = command([], env={"HOME": str(home), "PATH": "/usr/bin:/bin"}, cwd=home)
    assert time.monotonic() - started < 10
    assert rows["pi"]["binary"] and rows["pi"]["version"] is None
    assert rows["crush"]["binary"] and rows["crush"]["version"] is None
    assert rows["opencode"]["version"] == "2.4.1-pre"
    try:
        os.kill(int(slow_pid_file.read_text()), 0)
    except ProcessLookupError:
        pass
    else:
        raise AssertionError("timed-out version probe was not reaped")

    (local / "opencode").write_text(f"#!{sys.executable}\n" + f"""
import os, sys
allowed = {provider_keys!r}
assert 'GITHUB_TOKEN' not in os.environ and 'SMITHERS_CLOUD_TOKEN' not in os.environ
assert os.environ.get('NO_COLOR') == '1' and os.environ['PATH'] == '/usr/bin:/bin'
assert sys.argv[1] == 'models' and len(sys.argv) in (2, 3)
provider = sys.argv[2] if len(sys.argv) == 3 else None
assert provider in (None, 'kimi-for-coding', 'cerebras')
expected = (['KIMI_API_KEY'] if provider == 'kimi-for-coding' else
            ['CEREBRAS_API_KEY'] if provider == 'cerebras' else allowed)
assert [key for key in allowed if key in os.environ] == expected
provider = provider or 'openrouter'
print(provider + '/org/model@stable')
print(provider + '/org/model@stable')
print(provider + '/accidental/' + os.environ[expected[0]])
print('elsewhere/model')
print('warning: tool uses a model / configuration')
print(provider + '/stderr-id', file=sys.stderr)
""")
    env = {key: sentinel for key in provider_keys + ["GITHUB_TOKEN", "SMITHERS_CLOUD_TOKEN"]}
    env.update({"HOME": str(home), "PATH": ".:relative:/usr/bin:/bin"})
    assert models("opencode", env=env) == ["openrouter/org/model@stable", "elsewhere/model"]
    assert models("opencode-kimi", env=env) == ["kimi-for-coding/org/model@stable"]
    assert models("opencode-cerebras", env=env) == ["cerebras/org/model@stable"]
    (local / "opencode").write_text(f"#!{sys.executable}\nimport sys\nprint({sentinel!r})\nsys.exit(7)\n")
    assert models("opencode", env=env, code=1)["error"] == "model_list_probe_failed"

assert models("claude", data={}, code=1)["error"] == "model_list_unavailable"
assert models("opencode", data={}, code=1)["error"] == "harness_unavailable"
fixture_models = {"home": "/fixture", "files": ["/fixture/.local/bin/opencode"],
                  "model_lists": [{"name": "/fixture/.local/bin/opencode models",
                                   "value": "".join(f"example/id-{n}\n" for n in range(4100))}]}
catalog = models("opencode", data=fixture_models)
assert len(catalog) == 4096 and catalog[4095] == "example/id-4095"

print("Harness detection matched host path precedence, bounded probes, account signals, and credential isolation.")
