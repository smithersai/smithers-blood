"""Compare the pinned OpenCode source trees without editing either checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check import HERE, invoke, render, verify

TS_TREE = "608f35fcab4c270ea134f5468fb447f62ea6b429"
BASE_TREE = "df4b57c61ebbdc4fc95c1bd5a4fbf4af28955f8e"
HEAD_TREE = "a929af49df89cf57f611315ead4c15f4faa09cd7"
MANIFEST = "e1c4d584fb0fcc34c22e4a528fd01a01ed92dced"


def oid(kind, payload):
    header = f"{kind} {len(payload)}".encode() + b"\0"
    return hashlib.sha1(header + payload, usedforsecurity=False).digest()


def tree_id(directory):
    """Reconstruct Git tree IDs for these ordinary, non-executable source files."""
    entries = []
    for path in directory.iterdir():
        name = path.name.encode("utf-8")
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        if path.is_dir():
            entries.append((name + b"/", b"40000 " + name + b"\0" + tree_id(path)))
        elif path.is_file() and not (path.stat().st_mode & 0o111):
            entries.append((name, b"100644 " + name + b"\0" + oid("blob", path.read_bytes())))
        else:
            raise ValueError("unexpected entry in source tree")
    return oid("tree", b"".join(record for _, record in sorted(entries)))


def check_tree(root, expected):
    if root.is_symlink() or tree_id(root).hex() != expected:
        raise ValueError(f"Expected the upstream {expected} tree at {root}")


def capture(command, cwd, data=None):
    result = subprocess.run(command, cwd=cwd, check=True, text=True, encoding="utf-8",
                            input=data, stdout=subprocess.PIPE, timeout=180)
    return result.stdout


def probe(checkout, expected, adapter):
    source = checkout / "packages/ai-blood"
    manifest = source / "package.blood"
    if manifest.is_symlink() or oid("blob", manifest.read_bytes()).hex() != MANIFEST:
        raise ValueError("Changed AI package manifest")
    check_tree(source / "src", expected)
    with TemporaryDirectory(prefix="opencode-probe-") as work:
        root = Path(work)
        ai = root / "ai"
        shutil.copytree(source / "src", ai / "src")
        shutil.copyfile(manifest, ai / "package.blood")
        # Keep the AI package manifest and sources unchanged. Only the probe
        # depends on canonical for duplicate member detection.
        canonical = HERE.parents[3] / "packages/canonical"
        shutil.copytree(canonical / "src", root / "canonical/src")
        shutil.copyfile(canonical / "package.blood", root / "canonical/package.blood")
        (root / "src").mkdir()
        shutil.copyfile(HERE.parent / "src/CASES.config.blood", root / "src/CASES.config.blood")
        code = (HERE / "probe.blood.in").read_text()
        call = (HERE / (adapter + ".blood.in")).read_text()
        (root / "src/main.blood").write_text(code.replace("    // SUBMIT", call.rstrip()))
        (root / "workspace.blood").write_text('Workspace { members: [".", "ai", "canonical"], toolchain: "0.0.30" }\n')
        (root / "package.blood").write_text('Package { name: "probe", entry: "opencode.parity.main", '
                                            'deps: [Dep { name: "ai" }, Dep { name: "canonical" }], caps: [.Stdio] }\n')
        capture(["blood", "lint", "--offline", "src"], root)
        capture(["blood", "build", "--dev", "--offline", "-o", "probe"], root)
        return json.loads(capture([str(root / "probe")], root))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, help="path to opencode-parity")
    parser.add_argument("base", type=Path, help="trusted OpenCode first parent")
    parser.add_argument("merge", type=Path, help="trusted OpenCode merge with packages/ai dependencies")
    parser.add_argument("--report", type=Path, help="write a standalone HTML comparison")
    args = parser.parse_args()
    program = args.program.resolve(strict=True)
    ai = args.merge.resolve(strict=True) / "packages/ai"
    check_tree(ai / "src", TS_TREE)
    cases = invoke(program, "", 0, "--cases")
    reference = json.loads(capture(["bun", "--no-install", "--no-env-file", str(HERE / "reference.ts"),
                                    str(ai)], HERE, json.dumps(cases)))
    parent = probe(args.base, BASE_TREE, "direct")
    merge = probe(args.merge, HEAD_TREE, "fallible")
    report = verify(program, reference, parent, merge)
    render(program, dict(reference=reference, parent=parent, merge=merge), args.report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled for the upstream check")
    main()
