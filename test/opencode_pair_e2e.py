"""End-to-end process, privacy and status contract for opencode compare."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

cli = [str(Path(sys.argv[1]).resolve()), "opencode", "compare"]
secret = "raw-only-do-not-publish"
title = "A repeated\n  multiline case " + secret
calls = 0


def invoke(value, *args, code=0):
    global calls
    data = value if isinstance(value, bytes) else json.dumps(value).encode()
    run = subprocess.run(cli + list(args), input=data, capture_output=True, timeout=30)
    calls += 1
    assert secret.encode() not in run.stdout + run.stderr
    assert run.returncode == code, (args, code, run.returncode, run.stderr[:180])
    if code == 2:
        assert not run.stdout and run.stderr
        return
    assert not run.stderr and run.stdout
    if args and args[0] in ("render", "--help"):
        return run.stdout.decode()
    result = json.loads(run.stdout)
    if not args:
        assert result["exitCode"] == code and result["safeHead"] is None
    return result


def process(*labels, errors=0, diagnostic=False, ms=15, passed=1):
    failed = len(labels) + int(diagnostic)
    lines = [secret]
    lines += ["(fail) " + label + " [" + str(ms) + ".10ms]" for label in labels]
    if diagnostic:
        lines.append(f"error: Cannot find package 'prettier' from '/tmp/{secret}.ts'")
    lines += ["", f" {passed} pass", " 1 skip", f" {failed} fail"]
    if errors:
        lines.append(" 1 error" if errors == 1 else f" {errors} errors")
    lines += [" 15 snapshots, 23822 expect() calls", f"Ran {passed + failed + 1} tests across 1 file. [2.88s]"]
    return {"log": "\r\n".join(lines) + "\r\n", "elapsedMs": ms, "exitCode": int(bool(failed or errors))}


def batch(name, a, b, phase="audit"):
    return dict(project="packages/core", script="bun test", files=[f"./{name}.test.ts"], phase=phase, parent=a, merge=b)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def check():
    assert "compare capture" in invoke(b"", "--help")
    guide = Path(__file__).resolve().parents[1] / "packages/ci/report/PAIR.md"
    example = json.loads(guide.read_text().split("```json\n")[1].split("```")[0])
    recorded = invoke(example, "capture")
    assert invoke(recorded, code=1)["shared"] == 1
    assert "1</strong> failure" in invoke(recorded, "render", code=1)
    input_doc = dict(schema="smithers.opencode.capture.v1", runtime="Bun 1.4.5",
                     base="a" * 40, commit="b" * 40, batches=[
                         batch("selected", process(), process(), "selected"),
                         batch("repeated", process(title, title, errors=3), process(title, errors=3)),
                         batch("other", process("x"), process("x", title)),
                         batch("load", process(errors=1, diagnostic=True), process(errors=1, diagnostic=True, ms=35)),
                         batch("gone", process("z"), process()),
                         batch("new", process(), process("w")),
                     ])
    pair = invoke(input_doc, "capture")
    assert pair["schema"] == "smithers.opencode.pair.v1"
    assert pair["batches"][1]["parent"]["failures"] == [digest(title)] * 2
    assert pair["batches"][3]["merge"]["diagnostics"] == ["Missing Prettier"]
    doc = invoke(pair, code=1)
    assert doc["pair"] == pair and doc["schema"] == "smithers.opencode.comparison.v1"
    assert [m["outcome"] for m in doc["matches"]] == ["passed", "changed", "changed", "shared", "cleared", "added"]
    assert doc["matches"][1]["cleared"] == doc["matches"][2]["added"] == [digest(title)]
    assert [doc[k] for k in ("shared", "added", "cleared", "sharedDiagnostics")] == [2, 2, 2, 1]
    assert doc["parent"]["elapsedMs"] == 90 and doc["merge"]["elapsedMs"] == 110
    for side in ("parent", "merge"):
        row = doc[side]
        assert row["falseGreen"] is True and row["failedBatches"] == 4
        assert [row[k] for k in ("failed", "errors", "skipped", "assertions", "snapshots")] == [5, 4, 6, 6 * 23822, 90]
    label = "</script><img src=x> @@STYLE@@ & 雪"
    page = invoke(pair, "render", "--title", label, "--pr", "77775", code=1)
    assert "Merge blocked" in page and label not in page and "@@STYLE@@" in page
    assert "default-src 'none'" in page
    embedded = page.split('<script type="application/json" id="comparison">')[1].split("</script>")[0]
    assert json.loads(embedded) == doc
    one = pair["batches"][0]
    clean = dict(pair, batches=[one])
    assert invoke(clean)["merge"]["falseGreen"] is None
    assert "Merge batches passed" in invoke(clean, "render")
    empty = dict(one, parent=dict(one["parent"], passed=0))
    partial = dict(clean, batches=[empty])
    assert invoke(partial, code=3)["matches"][0]["outcome"] == "incomplete"
    assert "Evidence incomplete" in invoke(partial, "render", code=3)
    assert invoke(dict(pair, batches=[empty, pair["batches"][1]]), code=1)["parent"]["falseGreen"] is None
    assert invoke(dict(pair, batches=[dict(one, merge=dict(one["merge"], exitCode=8))]), code=1)["merge"]["failed"] == 0

    for args in [("capture", "render"), ("render", "--pr", "zero"), ("render", "--title"), ("--run",)]:
        invoke(clean, *args, code=2)
    for data in [b"", b"\xff", b"{}", b'{"schema":null,' + json.dumps(pair).encode()[1:],
                 dict(pair, runtime="\0"), dict(pair, unexpected=secret), dict(pair, commit=pair["base"]),
                 dict(pair, batches=[]), dict(pair, schema="other"), dict(pair, batches=[one, one]),
                 {k: v for k, v in pair.items() if k != "schema"}]:
        invoke(data, code=2)
    for changes in [dict(files=["../x"]), dict(files=["./x//b"]), dict(project="../dir"), dict(phase="other"),
                    dict(files=[]), dict(script="<\n>"), dict(extra=True)]:
        invoke(dict(clean, batches=[dict(one, **changes)]), code=2)
    for changes in [dict(failures=["a"]), dict(failed=1), dict(exitCode=256), dict(passed=-1), dict(passed=1.5),
                    dict(errors=1), dict(elapsedMs=604800001), dict(log=secret)]:
        invoke(dict(clean, batches=[dict(one, merge=dict(one["merge"], **changes))]), code=2)
    log = process()["log"].replace("1 skip", "2 filtered out\n 1 todo")
    counted = invoke(dict(input_doc, batches=[batch("mixed", dict(process(), log=log), process(), "selected")]), "capture")
    total = invoke(counted)["parent"]
    assert total["todo"] == 1 and total["filteredOut"] == 2 and total["skipped"] == 0
    html = invoke(counted, "render")
    assert "Todo" in html and "Filtered out" in html
    for log in [" 1 pass", " 1 pass\n 1 pass\n 0 fail\nRan 1 test across 1 file. [1s]",
                process()["log"] * 2, process()["log"].replace("1 file", "2 files"),
                process()["log"].replace("2 tests", "3 tests"), process()["log"].replace("1 skip", "1 filtered out"),
                process(title)["log"].replace("(fail)", "(error)"), process()["log"] + "extra\n"]:
        invoke(dict(input_doc, batches=[batch("bad", dict(process(), log=log), process())]), "capture", code=2)
    print(f"OpenCode pair comparison passed {calls} CLI invocations")


if __name__ == "__main__":
    check()
