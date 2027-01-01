"""Compile the public consumer offline, then query only host-selected local reports."""

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[1]


def build(root):
    for path in ("chain", "chain/codemode", "chain/sqlite", "capability", "canonical", "crypto", "codemode", "database"):
        source = PACKAGES / path
        dest = root / "packages" / path
        shutil.copytree(source / "src", dest / "src")
        shutil.copy(source / "package.blood", dest)
    (root / "workspace.blood").write_text(
        'Workspace { members: [".", "packages/*", "packages/chain/codemode", "packages/chain/sqlite"], toolchain: "0.0.30" }\n'
    )
    (root / "package.blood").write_text("""Package {
    name: "saved-queries"
    entry: "saved_queries.main"
    caps: [.Env, .Process, .Fs, .Stdio]
    ffi: .Some { value: Ffi { symbols: [] } }
    deps: [
        Dep { name: "chain" },
        Dep { name: "chain.codemode", caps: [.Env, .Process] },
        Dep { name: "chain.sqlite", caps: [.Fs], allow_ffi: true },
        Dep { name: "codemode", caps: [.Env, .Process] },
        Dep { name: "database", allow_ffi: true },
        Dep { name: "capability" },
        Dep { name: "canonical" }
    ]
}
""")
    (root / "src").mkdir()
    shutil.copy(HERE / "reader.blood.in", root / "src/main.blood")
    example = (HERE.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
    (root / "src/usage.blood").write_text(example + """
test "library example" {
    assert example()? is .Done { value } && value.as_str() == .Some("ready")
}
""")
    subprocess.run(["blood", "lint", "src"], check=True, cwd=root)
    subprocess.run(["blood", "test", "--engine", "native", "--guard", "src"], check=True, cwd=root)
    subprocess.run(["blood", "build", "--offline", "-o", "reader"], check=True, cwd=root)


def read_journal(database):
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
        rows = connection.execute("SELECT position,record,digest FROM chain_v1_events ORDER BY position").fetchall()
        head = connection.execute("SELECT size,digest FROM chain_v1_head WHERE id=1").fetchone()
    previous = ""
    for i, (position, raw, digest) in enumerate(rows):
        previous = hashlib.sha256(f"smithers.chain/v1\n{previous}\n{raw}".encode()).hexdigest()
        assert position == i and digest == previous
    assert head == (len(rows), previous)
    return [json.loads(row[1]) for row in rows]


def oracle(plan):
    if "opencode" in plan:
        project = plan["opencode"]
        native = project["native"]
        change = plan["evidence"]["change"]
        candidates = {x["target"]: x for x in change["candidates"]}
        failed = set(native["failures"] if native else [])
        rows = []
        for item in plan["decisions"]:
            target = item["target"]
            distance = candidates[target]["graphDistance"]
            reason = ("full-package" if project["base"] is None else "edited" if distance == 0 else
                      "reachable" if distance > 0 else "conservative" if item["mandatory"] else "retained")
            status = "unrun" if native is None else "failed" if target in failed else "passed"
            rows.append(dict(target=target, distance=distance, score=item["probability"],
                             reason=reason, status=status, mandatory=item["mandatory"]))
        summary = dict(commit=change["commit"], base=project["base"], total=len(rows),
                       packageRoot=project["packageRoot"], sourceFiles=project["sourceFiles"])
        for name in ["executed", "passed", "failed"]:
            summary[name] = native[name] if native else None
        kind, key, lookup = "Tests", "target", "Test"
    else:
        rows = [{k: row[k] for k in ("file", "project", "distance", "reason", "score")}
                for row in plan["decisions"] if row["run"]]
        summary = {k: plan[k] for k in ("commit", "base", "total", "selected")}
        kind, key, lookup = "Selected", "file", "Explain"
    queries, values = [{"_tag": "Summary"}], [summary]
    for i in range(0, len(rows), 50):
        queries.append(dict(_tag=kind, offset=i, limit=50))
        values.append(rows[i:i + 50])
    if rows:
        queries.append({"_tag": lookup, key: rows[0][key]})
        values.append(dict(rows[0], run=True) if lookup == "Explain" else rows[0])
    if lookup == "Explain":
        hidden = next((row for row in plan["decisions"] if not row["run"]), None)
        if hidden:
            queries.append({"_tag": lookup, key: hidden["file"]})
            values.append(None)
    queries.append({"_tag": lookup, key: 'absent" }); // \n 🧭'})
    values.append(None)
    return queries, values, len(rows)


def verify(root, report, database, runtime):
    queries, expected, count = oracle(json.loads(report.read_text()))
    database.touch(mode=0o600)

    def run(path, plan, code):
        result = subprocess.run([root / "reader", path, report, database, json.dumps(plan, ensure_ascii=False)],
                                cwd=root, text=True, capture_output=True, timeout=120)
        assert result.returncode == code, (result.returncode, result.stderr[:250])
        return result.stdout

    # Fail the first attempt before any report result. An unavailable host
    # must not claim null as a completed lookup or advance the call cursor.
    absent = root / "no-provider"
    run(absent, [{"_tag": "Summary", "code": "ignored"}], 2)
    assert database.stat().st_size == 0
    run(absent, queries, 2)
    prefix = read_journal(database)
    assert [row["_tag"] for row in prefix] == ["ChainStarted", "CallSettled", "LinkAuthored", "LinkEnded"]
    run(absent, list(reversed(queries)), 3)
    assert read_journal(database) == prefix
    first = run(runtime, queries, 0)
    assert json.loads(first) == {"_tag": "Done", "value": expected}
    log = read_journal(database)
    assert log[:4] == prefix and len(log) == 5 + len(queries)
    assert log[-1]["outcome"] == json.loads(first)
    settled = log[4:-1]
    for ordinal, event in enumerate(settled):
        assert event["_tag"] == "CallSettled" and event["key"]["ordinal"] == ordinal
        assert event["name"] == "ci." + queries[ordinal]["_tag"].lower()
        assert event["result"] == expected[ordinal]
    # Simulate a clean stop between the final call receipt and LinkEnded
    # inside this disposable fixture. Replay must use the settled prefix.
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM chain_v1_events WHERE position=?", (len(log) - 1,))
        connection.execute("""UPDATE chain_v1_head SET size=size-1,
            digest=(SELECT digest FROM chain_v1_events ORDER BY position DESC LIMIT 1) WHERE id=1""")
    assert read_journal(database) == log[:-1]
    assert run(absent, queries, 0) == first
    assert read_journal(database) == log
    # A third new process can read the terminal without any live provider.
    assert run(absent, queries, 0) == first
    run(absent, list(reversed(queries)), 3)
    assert read_journal(database) == log
    print("verified", count, "rows from", expected[0]["total"], "entries,", len(queries), "queries,", len(log), "events")


def main():
    runtime = Path(sys.argv[1]).resolve(strict=True)
    reports = [Path(name).resolve(strict=True) for name in sys.argv[2:]]
    assert (runtime / "provider.mjs").is_file()
    with tempfile.TemporaryDirectory(prefix="chain-reader-") as directory:
        root = Path(directory)
        build(root)
        if not reports:
            sample = root / "demo.json"
            sample.write_text(json.dumps(dict(commit="new", base="old", total=2, selected=1, decisions=[
                dict(file="a.ts", project=".", distance=0, score=1, reason="edited", run=True),
                dict(file="b.ts", project=".", distance=-1, score=0, reason="predicted-skip", run=False)
            ])))
            reports.append(sample)
        for i, report in enumerate(reports):
            verify(root, report, root / f"journal-{i}.db", runtime)


if __name__ == "__main__":
    main()
