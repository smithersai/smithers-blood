"""Exercise the installed search CLI against synthetic inputs and optional real runs."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


def expected(source):
    if "opencode" not in source:
        rows = [
            dict(target=row["file"], distance=row["distance"], score=row["score"],
                 reason=row["reason"], status="selected")
            for row in source["decisions"] if row["run"]
        ]
        return "files", source["commit"], rows
    change = source["evidence"]["change"]
    scope = source["opencode"]
    native = scope["native"]
    failed = set(native["failures"]) if native else set()
    distances = {row["target"]: row["graphDistance"] for row in change["candidates"]}
    rows = []
    for row in source["decisions"]:
        target = row["target"]
        distance = distances[target]
        reason = ("full-package" if scope["base"] is None else "edited" if distance == 0
                  else "reachable" if distance > 0 else "conservative" if row["mandatory"] else "retained")
        status = "unrun" if not native else "failed" if target in failed else "passed"
        rows.append(dict(target=target, distance=distance, score=row["probability"], reason=reason, status=status))
    return "tests", change["commit"], rows


def main(binary, *reports):
    binary = Path(binary).resolve(strict=True)
    calls = 0
    with tempfile.TemporaryDirectory(prefix="search-cli-") as folder:
        def invoke(data, *args, code=0):
            nonlocal calls
            calls += 1
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            # No PATH executables, live workspace, installed provider or network input.
            proc = subprocess.run([binary, "opencode", "search", *args], cwd=folder, env={"PATH": folder},
                                  input=raw, capture_output=True, timeout=20)
            assert proc.returncode == code, (args, proc.returncode, proc.stderr[:180])
            if code:
                assert not proc.stdout and proc.stderr and b"hidden" not in proc.stderr
            else:
                assert not proc.stderr and b"hidden" not in proc.stdout
                return proc.stdout

        def check(source, term, limit=37, insensitive=False):
            kind, commit, rows = expected(source)
            fold = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZKſ", "abcdefghijklmnopqrstuvwxyzks")
            def norm(text):
                return text.translate(fold) if insensitive else text
            matches = [row for row in rows if norm(term) in norm(row["target"])]
            flags = ["--ignore-case"] if insensitive else []
            found = []
            offset = 0
            while True:
                raw = invoke(source, *flags, "--limit", str(limit), "--offset", str(offset), "--", term)
                page = json.loads(raw)
                following = offset + limit if len(matches) > offset + limit else None
                assert page == dict(kind=kind, commit=commit, matched=len(matches), offset=offset,
                                    nextOffset=following, hits=matches[offset:offset + limit]), (kind, term, offset)
                found += page["hits"]
                if following is None:
                    break
                offset = page["nextOffset"]
            assert found == matches
            return len(found)

        files = dict(commit="head", base="base", total=4, selected=3, internal="hidden",
                     decisions=[dict(file=name, project=".", distance=0 if run else -1,
                                     score=0.5, reason="edited" if run else "predicted-skip", run=run)
                                for name, run in [("--help", True), ("hidden.ts", False), ("A.ts", True), ("雪.ts", True)]])
        assert b"Usage:" in invoke(b"", "--help")
        assert check(files, "--help") == 1 and check(files, ".ts", 1) == 2
        assert check(files, "hidden") == 0 and check(files, "雪") == 1
        assert check(files, "A.TS", insensitive=True) == 1 and check(files, "^.*$") == 0
        assert json.loads(invoke(files, ".ts"))["matched"] == 2
        files["decisions"][1]["file"] = "still-hidden.ts"
        files["decisions"][2]["file"] = "Kelvin.tſ"
        assert check(files, "kelvin.ts", insensitive=True) == 1
        assert check(files, "kelvin.ts") == 0
        suite = runpy.run_path(str(Path(__file__).resolve().parents[3] / "codemode/check-suite.py"))["example"]()
        assert check(suite, "#ai.") == 2
        suite["opencode"]["native"] = dict(executed=2, passed=1, failed=1, failures=[suite["decisions"][0]["target"]])
        assert check(suite, "EXAMPLE", 1, True) == 2
        for args in [[], [""], ["--"], ["-"], ["x", "y"], ["--run", "x"], ["--include-excluded", "x"],
                     ["--ignore-case", "Δ"], ["--ignore-case", "--ignore-case", "x"], ["--limit", "0", "x"],
                     ["--limit", "101", "x"], ["--offset", "-1", "x"], ["--offset", "+2", "x"],
                     ["--offset", "9007199254740992", "x"], ["--limit", "1", "--limit", "2", "x"],
                     ["--offset", "0", "--offset", "0", "x"], ["--limit", "x"], ["x\n"], ["λ" * 65]]:
            invoke(files, *args, code=2)
        for raw in [b'{"hidden":1}', b"\xff", b" " * (16 * 1024 * 1024 + 1), dict(files, total=3),
                    json.dumps(files).replace('"selected": 3', '"selected": 3, "selected": 3').encode()]:
            invoke(raw, ".ts", code=2)
        for path in reports:
            report = json.loads(Path(path).read_bytes())
            kind, _, rows = expected(report)
            every = "#" if kind == "tests" else "/"
            assert check(report, every) == len(rows)
            extra = check(report, "VIDEO" if kind == "tests" else "TEST", 7, True)
            print(f"{kind}: all {len(rows)} rows in order, {extra} filtered matches")
        assert not list(Path(folder).iterdir())
        print(f"Verified {calls} searches and refusals")


if __name__ == "__main__":
    main(*sys.argv[1:])
