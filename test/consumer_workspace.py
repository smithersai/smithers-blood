"""Stage a consumer with the transitive packages selected by the Blood compiler."""
import json
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def dependencies(graph, names):
    members = {row["name"]: row for row in graph["members"]}
    pending = list(names)
    visited = set()
    directories = []
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        member = members[name]
        directory = Path(member["dir"])
        if directory.parts[:1] != ("packages",) or ".." in directory.parts:
            raise ValueError(f"Expected a package directory for {name}")
        directories.append(directory.as_posix())
        for edge in member["deps"] + member["test_deps"]:
            if edge["kind"] == "workspace":
                pending.append(edge["target"])
            elif edge["kind"] != "blood":
                raise ValueError(f"Unsupported dependency in {name}: {edge}")
    return sorted(directories)


def stage(root, consumers, names):
    graph = json.loads(subprocess.check_output(
        ["blood", "--frozen", "pkg", "graph", "--json"], cwd=ROOT, stdin=subprocess.DEVNULL
    ))
    directories = dependencies(graph, names)
    for directory in directories:
        source, dest = ROOT / directory, root / directory
        shutil.copytree(source / "src", dest / "src")
        shutil.copyfile(source / "package.blood", dest / "package.blood")
    shutil.copyfile(ROOT / "package.lock", root / "package.lock")
    paths = json.dumps([*consumers, *directories])
    toolchain = json.dumps(graph["toolchain"])
    (root / "workspace.blood").write_text(f"Workspace {{ members: {paths}, toolchain: {toolchain} }}\n")
