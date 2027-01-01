"""Exercise Code Mode envelopes across the public CLI with a test transport."""
import copy
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

# Deliberately a transport stub. It consumes data only and never runs the supplied source.
STUB = r'''
const request = await Bun.stdin.json()
const reply = request.code
const json = (value) => JSON.stringify({ok:true,value,toolCalls:[]})
switch (reply) {
  case "crash":
    process.stdout.write(json("discard this"))
    process.exitCode = 42
    break
  case "projection":
    process.stdout.write(json(request.report))
    break
  case "binary":
    process.stdout.write(Buffer.concat([Buffer.from('{"ok":true,"toolCalls":[],"value":"'),Buffer.from([0xff]),Buffer.from('"}')]))
    break
  case "chunks": {
    const bytes = Buffer.from(json("A雪☀️🙂"))
    for (let n = 0; n < bytes.length; ++n) process.stdout.write(bytes.subarray(n, n + 1))
    break
  }
  case "exact":
  case "oversized": {
    const room = 262144 - Buffer.byteLength(json(""))
    process.stdout.write(json("A".repeat(room + Number(reply === "oversized"))))
    break
  }
  default: process.stdout.write(reply)
}
'''

def main(binary):
    cli = Path(binary).resolve(strict=True)
    failures = []
    cases = 0
    with TemporaryDirectory(prefix="Code Mode 雪 ") as work:
        root = Path(work)
        plan = root / "plan.json"
        (root / "provider.mjs").write_text(STUB, encoding="utf-8")
        first = {"file": "pkg/雪\n🙂.test.ts", "project": "pkg", "distance": 0, "score": 1, "reason": "edited", "run": True}
        omitted = {"file": "hidden.ts", "project": ".", "distance": -1, "score": 0, "reason": "predicted-skip", "run": False}
        report = {"commit": "abc", "base": "base", "total": 2, "selected": 1,
                  "decisions": [first, {**omitted, "private": "not a row field"}],
                  "extra": "hidden", "excluded": [{"file": "never exposed"}], "include_excluded": True}
        plan.write_text(json.dumps(report), encoding="utf-8")

        def check(title, code, exit_code, expected=None, error=b"invalid or oversized response", *, include=False):
            nonlocal cases
            cases += 1
            args = [cli, "codemode", "--report", plan, "--runtime", root, "--code", code]
            if include:
                args.append("--include-excluded")
            p = subprocess.run(args, cwd=root, capture_output=True, check=False, timeout=15)
            if p.returncode != exit_code or (exit_code == 2 and (p.stdout or error not in p.stderr)):
                failures.append((title, p.returncode, p.stdout[:100], p.stderr[:100]))
            elif exit_code != 2:
                got = json.loads(p.stdout)
                if p.stderr or got["ok"] != (exit_code == 0) or got.get("value", got.get("error")) != expected:
                    failures.append((title, "wrong projection or diagnostic", p.stdout[:100], p.stderr[:100]))

        check("selected fields only", "projection", 0, {"commit": "abc", "base": "base", "total": 2,
              "selected": [{k: v for k, v in first.items() if k != "run"}]})
        check("explicit projection keeps only permitted decision fields", "projection", 0,
              {"commit": "abc", "base": "base", "total": 2,
               "selected": [{k: v for k, v in first.items() if k != "run"}],
               "excluded": [{k: v for k, v in omitted.items() if k != "run"}]}, include=True)
        check("provider exit wins over stdout", "crash", 2, error=b"unavailable")
        check("chunked utf8", "chunks", 0, "A雪☀️🙂")
        check("invalid provider bytes", "binary", 2)
        check("response exactly at byte limit", "exact", 0, "A" * (262144 - len('{"ok":true,"value":"","toolCalls":[]}')))
        check("response over byte limit", "oversized", 2)
        check("valid null", '{"ok":true,"value":null,"toolCalls":[]}', 0, None)
        guest = {"kind": "ExecutionFailure", "message": "☀️", "suggestions": ["retry"], "location": {"line": 1, "column": 0}}
        check("preserved guest error", json.dumps({"ok": False, "error": guest, "toolCalls": []}), 1, guest)
        check("named call and warning", json.dumps({"ok": True, "value": 42, "toolCalls": [{"name": "ci.summary"}],
              "warnings": [guest], "logs": ["雪"], "truncated": True}), 0, 42)
        for title, wire in [
            ("call without a name", '{"ok":true,"value":42,"toolCalls":[{}]}'),
            ("wrong call type", '{"ok":true,"value":42,"toolCalls":[false]}'),
            ("ambiguous error", '{"ok":false,"value":42,"error":{"kind":"E"},"toolCalls":[]}'),
            ("repeated outcome", '{"ok":false,"ok":true,"value":42,"toolCalls":[]}'),
            ("malformed log", '{"ok":true,"value":42,"logs":[1],"toolCalls":[]}'),
            ("malformed truncation", '{"ok":true,"value":42,"truncated":"true","toolCalls":[]}'),
            ("nameless error", '{"ok":false,"error":{"kind":""},"toolCalls":[]}'),
        ]:
            check(title, wire, 2)
        for title, change in [
            ("invalid filename scalar", {"file":"pkg/\ud800.test.ts"}),
            ("impossible filename", {"file":"pkg/x\0.ts"}),
            ("contradictory selection", {"reason":"predicted-skip"}),
            ("edited at nonzero distance", {"distance": 4}),
        ]:
            wrong = copy.deepcopy(report)
            wrong["decisions"][0].update(change)
            plan.write_text(json.dumps(wrong), encoding="utf-8")
            check(title, "projection", 2, error=b"Expected a CI plan")
        # Invalid bytes and escaped malformed scalars take different paths.
        wire = json.dumps(report).encode()
        plan.write_bytes(wire.replace(b"abc", b"ab\xff"))
        check("invalid report bytes", "projection", 2, error=b"must be UTF-8")
        size = 16 * 1024 * 1024
        with plan.open("wb") as f:
            f.write(wire)
            f.write(b" " * (size - len(wire)))
        check("report exactly at byte limit", '{"ok":true,"value":true,"toolCalls":[]}', 0, True)
        with plan.open("ab") as f:
            f.write(b" ")
        check("report over byte limit", "projection", 2, error=b"regular file")
        plan.write_bytes(wire)
        check("source over byte limit", "🚀" * 16384 + "!", 2, error=b"65536 bytes")
    if failures:
        raise AssertionError(f"{len(failures)} out of {cases} checks failed\n" +
                             "\n".join(map(str, failures)))
    print(f"Code Mode passed {cases} boundary checks")

if __name__ == "__main__":
    main(*sys.argv[1:])
