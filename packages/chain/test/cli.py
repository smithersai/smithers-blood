"""Exercise both installed commands, typed CI queries and sealed offline replay."""
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import signal
import time
import sqlite3
import stat
import subprocess
import sys
import tempfile

from provider import oracle, read_journal

HERE = Path(__file__).resolve().parent
BLOOD = runpy.run_path(str(HERE.parents[1] / "codemode/check-suite.py"))["example"]
FILES = {
    "commit": "tip", "base": "base", "total": 2, "selected": 1, "diagnostics": "private sentinel",
    "decisions": [
        dict(file="a/selected.ts", project="a", score=0.9, distance=0, reason="edited", run=True),
        dict(file="a/omitted.ts", project="a", score=0.1, distance=-1, reason="predicted-skip", run=False),
    ],
}


def main(ci, general, runtime, *reports):
    commands = [Path(name).resolve(strict=True) for name in [ci, general]]
    provider = Path(runtime).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="chain-cli-") as scratch:
        work = Path(scratch)
        missing = work / "absent"
        report = work / "report.json"
        journal = work / "queries-雪.db"

        def invoke(binary, data, code=0, *, installed=False, extra=(), offline=False):
            raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            args = [binary, "codemode", "chain", "--report", report, "--journal", journal]
            if offline:
                args.append("--replay-only")
            elif not installed:
                args.extend(["--runtime", provider])
            result = subprocess.run([*args, *extra], input=raw, capture_output=True, timeout=150,
                                    cwd=work, env={"PATH": str(missing) if offline else os.environ["PATH"], "HOME": scratch})
            assert result.returncode == code, (code, result.returncode, result.stderr[:200])
            assert b"private sentinel" not in result.stderr + result.stdout
            if code:
                assert result.stderr.strip() and not result.stdout
            else:
                assert not result.stderr and result.stdout.endswith(b"\n")
            return result.stdout

        def invalid():
            report.write_text(json.dumps(FILES))
            good = [{"_tag": "Summary"}]
            ci, other = commands
            for bad in [b"\xff", b"[]", b" " * 65537, b"{}", b'[{"_tag":"Summary","_tag":"Summary"}]',
                        good * 65, [{"_tag": "Summary", "code": "private sentinel"}],
                        [{"_tag": "Test", "target": "wrong profile"}], [{"_tag": "Excluded"}],
                        [{"_tag": "Selected", "offset": 9007199254740992}]]:
                invoke(ci, bad, 2)
            for flags in [("--include-excluded",), ("--code", "private sentinel"), ("--replay-only",),
                          ("--journal", "other.db"), ("--runtime", str(missing))]:
                invoke(other, good, 2, extra=flags)
            invoke(other, good, 3, offline=True)
            assert not journal.exists()
            report.write_text("private sentinel")
            invoke(ci, good, 2)
            assert not journal.exists()
            report.write_text(json.dumps(FILES))
            unrelated = work / "unrelated.db"
            with closing(sqlite3.connect(unrelated)) as db:
                db.execute("CREATE TABLE keep (name TEXT)")
            prior = unrelated.read_bytes()
            journal.symlink_to(unrelated)
            invoke(other, good, 3)
            assert unrelated.read_bytes() == prior
            journal.unlink()
            unrelated.rename(journal)
            invoke(ci, good, 3)
            assert journal.read_bytes() == prior
            journal.unlink()

        invalid()

        def interrupt_after_first():
            # A deterministic boundary before the second provider can reply.
            # The test transport only serializes the projected input. It does
            # not evaluate any of the source or arguments.
            adapter = work / "transport"
            adapter.mkdir()
            (adapter / "provider.mjs").write_text("""
const {report, code} = await Bun.stdin.json()
const {commit, base, total, selected} = report
if (code === "return await tools.ci.summary({})") {
  if (await Bun.file("resume").exists()) process.exit(73)
  console.log(JSON.stringify({ok:true, value:{commit,base,total,selected:selected.length},toolCalls:[{name:"ci.summary"}]}))
} else {
  if (!await Bun.file("resume").exists()) {
    await Bun.write("ready", "second call")
    await Bun.sleep(12000)
    process.exit(74)
  }
  console.log(JSON.stringify({ok:true,value:selected,toolCalls:[{name:"ci.selected"}]}))
}
""")
            report.write_text(json.dumps(FILES))
            inputs, expected, _ = oracle(FILES)
            query = inputs[:2]
            args = [commands[0], "codemode", "chain", "--report", report, "--journal", journal, "--runtime", adapter]
            with subprocess.Popen(args, cwd=work, env={"PATH": os.environ["PATH"], "HOME": scratch},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  start_new_session=True) as child:
                try:
                    child.stdin.write(json.dumps(query).encode())
                    child.stdin.close()
                    deadline = time.monotonic() + 8
                    while not (adapter / "ready").exists():
                        assert time.monotonic() < deadline and child.poll() is None
                        time.sleep(0.01)
                    assert len(read_journal(journal)) == 5
                finally:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=8)
                assert child.returncode == -signal.SIGKILL and not child.stdout.read()
            invoke(commands[1], query, 4, offline=True)
            (adapter / "resume").touch()
            recovered = invoke(commands[1], query, installed=True, extra=("--runtime", adapter))
            assert json.loads(recovered)["value"] == expected[:2]
            assert len(read_journal(journal)) == 7
            assert invoke(commands[0], query, offline=True) == recovered
            journal.unlink()
            print("Recovered a killed host after the first settlement with no duplicate provider call")

        interrupt_after_first()

        plans = [FILES, BLOOD()] + [json.loads(Path(p).read_bytes()) for p in reports]
        for n, plan in enumerate(plans):
            first, other = commands[::(-1 if n % 2 else 1)]
            inputs, expected, rows = oracle(plan)
            original = json.dumps(plan, ensure_ascii=False).encode()
            report.write_bytes(original)
            invoke(first, inputs, 2, installed=True, extra=("--runtime", missing))
            assert stat.S_IMODE(journal.stat().st_mode) == 0o600
            assert len(read_journal(journal)) == 4
            before = journal.read_bytes()
            invoke(other, inputs, 4, offline=True)
            invoke(first, inputs[::-1], 3, offline=True)
            assert journal.read_bytes() == before
            result = invoke(other, inputs)
            assert json.loads(result) == {"_tag": "Done", "value": expected}
            assert b"private sentinel" not in journal.read_bytes()
            records = read_journal(journal)
            assert len(records) == len(inputs) + 5 and records[-1]["outcome"] == json.loads(result)
            before = journal.read_bytes()
            assert invoke(first, inputs, offline=True) == result
            report.write_bytes(original + b"\n")
            invoke(first, inputs, 3, offline=True)
            report.write_bytes(original)
            assert journal.read_bytes() == before
            with closing(sqlite3.connect(journal)) as db, db:
                db.execute("DELETE FROM chain_v1_events WHERE position=?", (len(records) - 1,))
                db.execute("UPDATE chain_v1_head SET size=size-1,digest=(SELECT digest FROM chain_v1_events ORDER BY position DESC LIMIT 1)")
            incomplete = journal.read_bytes()
            invoke(first, inputs, 4, offline=True)
            assert journal.read_bytes() == incomplete
            # Every query settled before the interruption. Only the terminal record is missing.
            assert invoke(other, inputs, installed=True, extra=("--runtime", missing)) == result
            assert read_journal(journal) == records
            with closing(sqlite3.connect(journal)) as db, db:
                db.execute("UPDATE chain_v1_head SET digest='stale'")
            invoke(first, inputs, 3, offline=True)
            journal.unlink()
            print("Verified", rows, "visible rows across", len(inputs), "queries, provider refusal, missing terminal record and sealed replay")


if __name__ == "__main__":
    main(*sys.argv[1:])
