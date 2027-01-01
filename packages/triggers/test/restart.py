"""Build an independent consumer and restart it with no shared process state."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    test = Path(__file__).resolve().parent
    packages = test.parent.parent
    with tempfile.TemporaryDirectory(prefix="triggers-") as scratch:
        root = Path(scratch)
        (root / "workspace.blood").write_text(
            'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n'
        )
        for name in ("database", "crypto", "triggers"):
            source = packages / name
            dest = root / "packages" / name
            shutil.copytree(source / "src", dest / "src")
            shutil.copyfile(source / "package.blood", dest / "package.blood")
        (root / "package.blood").write_text("""Package {
    name: "trigger-consumer"
    entry: "trigger_consumer.main"
    caps: [.Env, .Fs, .Stdio]
    ffi: .Some { value: Ffi { symbols: [] } }
    deps: [Dep { name: "triggers", allow_ffi: true }, Dep { name: "database", allow_ffi: true }]
}
""")
        (root / "src").mkdir()
        shutil.copyfile(test / "consumer.blood.in", root / "src" / "main.blood")
        subprocess.run(["blood", "lint", "src"], cwd=root, check=True, timeout=30)
        exe = root / "consumer"
        subprocess.run(
            ["blood", "build", "trigger_consumer.main", "--dev", "-o", str(exe)],
            cwd=root, check=True, timeout=120,
        )
        db = root / "private.sqlite"
        db.touch(mode=0o600)
        key = "hourly:1970-01-01T01:00:00.000Z"
        for step, outcome in [
            ("reserve", None), ("held", None), ("reclaim", "launched"),
            ("settle", "completed"), ("repeat", "completed"),
        ]:
            result = subprocess.run(
                [exe, db, step], cwd=root, check=True, text=True, capture_output=True, timeout=10
            )
            fire = {"triggerId": "hourly", "occurrence": 3600000, "outcome": outcome}
            if outcome:
                fire["runId"] = key
            if json.loads(result.stdout) != {"items": [fire]}:
                raise AssertionError((step, result.stdout))
            if result.stderr.strip() != (f"accepted {key}" if step == "reclaim" else ""):
                raise AssertionError((step, result.stderr))
        print("5 separate processes, 1 launch, 1 settled occurrence")


if __name__ == "__main__":
    main()
