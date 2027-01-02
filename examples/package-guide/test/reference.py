"""Check the entire package guide against an existing pinned Smithers checkout."""
import fnmatch
import json
from pathlib import Path
import subprocess
import sys


REVISION = "ab9230be5db134584945d7306f01fb7b9ed36cc0"


def check(checkout, index):
    def git(*args):
        return subprocess.check_output(["git", "-C", checkout, *args])

    result = json.loads(Path(index).read_bytes())
    assert result["source"] == REVISION
    workspace = json.loads(git("show", REVISION + ":package.json"))["workspaces"]
    specs = [spec.split("/") for spec in workspace if spec.startswith("packages/")]
    folders = git("ls-tree", "-r", "--name-only", REVISION, "--", "packages").decode().splitlines()
    expected = {}
    excluded = {}
    for filename in folders:
        *parts, leaf = filename.split("/")
        if leaf != "package.json" or not any(
            len(parts) == len(spec) and all(fnmatch.fnmatchcase(p, s) for p, s in zip(parts, spec))
            for spec in specs
        ):
            continue
        manifest = json.loads(git("show", REVISION + ":" + filename))
        paths = manifest.get("exports", {})
        expected["/".join(parts)] = manifest["name"], sorted(paths)
        excluded[manifest["name"]] = sorted(key for key, target in paths.items() if target is None)
    upstream = result["upstream"]
    assert len(upstream) == len(expected) == 74
    assert len(set(item["name"] for item in upstream)) == len(expected)
    assert {r["path"]: (r["name"], r["exports"]) for r in upstream} == expected
    members = {p["dir"]: p["name"] for p in result["packages"]}
    assert {r["name"]: r["excluded"] for r in upstream} == excluded
    assert sum(len(keys) for keys in excluded.values()) == 184
    assert sum(len(r["exports"]) for r in upstream) == 1311
    linked = set()
    for item in upstream:
        name = item["name"].removeprefix("@smthrs/")
        directory = {"cli": ".", "smithers-ci": "packages/ci"}.get(name, "packages/" + name)
        assert item["member"] == members.get(directory)
        if item["member"]:
            assert item["member"] == ("smithers-std" if name == "std" else name)
            assert item["member"] not in linked
            linked.add(item["member"])
    for family, size in [("flows", 29), ("agent", 17)]:
        root = "packages/smithers/" + family
        group = [r for r in upstream if r["path"] == root or r["path"].startswith(root + "/")]
        assert len(group) == size
        assert all(r["member"] for r in group)
    print("Matched", len(expected), "manifests with", sum(len(m[1]) for m in expected.values()),
          "export keys and", len(linked), "named counterparts")


if __name__ == "__main__":
    check(*sys.argv[1:])
