"""Validate the native guide against the three original Blood compiler listings."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def run(binary, revision, graph_file, public_file, tests_file):
    binary = Path(binary).resolve(strict=True)
    graph, signatures, tests = [json.loads(Path(f).read_bytes()) for f in (graph_file, public_file, tests_file)]
    with tempfile.TemporaryDirectory(prefix="guide-") as tmp:
        def invoke(g=graph, s=signatures, t=tests, rev=revision, success=True, html=False):
            paths = [Path(tmp) / f"{i}.json" for i in range(3)]
            for p, data in zip(paths, [g, s, t]):
                p.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
            cmd = [binary, rev, *paths]
            if not html:
                cmd.append("--json")
            proc = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=30)
            if not success:
                assert proc.returncode == 2 and not proc.stdout and proc.stderr, proc.stderr[:180]
                return
            assert proc.returncode == 0 and not proc.stderr, proc.stderr[:200]
            return proc.stdout.decode() if html else json.loads(proc.stdout)

        value = invoke()
        assert value["revision"] == revision and value["toolchain"] == graph["toolchain"]
        assert len(graph["members"]) == len(value["packages"])
        assert {m["name"] for m in graph["members"]} == {p["name"] for p in value["packages"]}
        total = 0
        for entry in graph["members"]:
            member = next(r for r in value["packages"] if r["name"] == entry["name"])
            assert member["dir"] == entry["dir"]
            for key in ("deps", "test_deps"):
                assert member[key] == [dict(name=d["name"], kind=d["kind"]) for d in entry[key]]
            prefix = ("" if member["dir"] == "." else member["dir"] + "/") + "src/"
            expected = [
                {field: item[field] for field in ("name", "file", "kind", "visibility", "sig")}
                for item in signatures["sigs"]
                if item["visibility"] == "pub" and item["kind"] != "impl" and item["file"].startswith(prefix)
            ]
            assert member["api"] == expected, entry["name"]
            total += len(expected)
            assert member["tests"] == [
                dict(name=item["name"], path=item["path"]) for item in tests["choices"] if item["path"].startswith(prefix)
            ]
        assert tests["listed"] == sum(len(p["tests"]) for p in value["packages"])
        assert graph["root"] not in json.dumps(value)
        invoke(rev="main", success=False)
        invoke(g=dict(graph, members=graph["members"] * 2), success=False)
        invoke(g=b'{"ok":true,"ok":false}', success=False)
        invoke(s=dict(signatures, skipped=1), success=False)
        invoke(t=dict(tests, scope="Reaching"), success=False)
        invoke(t=dict(tests, picked=0), success=False)
        invoke(t=dict(tests, choices=tests["choices"][:-1]), success=False)
        malformed = copy.deepcopy(tests)
        malformed["choices"][0]["path"] = "packages/flows/src/../other.blood"
        invoke(t=malformed, success=False)
        malicious = "</script><script>never()</script>@@JS@@"
        malformed["choices"][0].update(tests["choices"][0], name=malicious)
        page = invoke(t=malformed, html=True)
        assert malicious not in page and r"\u003cscript\u003enever()" in page
        print("Verified", len(graph["members"]), "members,", total, "public declarations and", tests["listed"],
              "tests, eight invalid inputs and literal handling of markup")


if __name__ == "__main__":
    run(*sys.argv[1:])
