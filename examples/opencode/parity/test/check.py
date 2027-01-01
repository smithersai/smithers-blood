"""Offline, external API and process checks for the pinned OpenCode experiment."""
import copy
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
FIXED = "116cec9aa7a0a11695aa234a85d7371f1e5fa5bed015cc781c4ffa66f304c149"
BEFORE = "8011b3018c8d682c965fb12ccfe2a75a948011451f8b8fcd84751c7316f26673"


def invoke(program, payload, code, *args):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    process = subprocess.run([program, *args], input=text, text=True, encoding="utf-8",
                             capture_output=True, timeout=30)
    assert process.returncode == code, (code, process.returncode, process.stderr[:200])
    if code == 2:
        assert not process.stdout and process.stderr
        return
    assert not process.stderr
    result = json.loads(process.stdout)
    if not args:
        assert result["reference"] == FIXED and result["grade"]["exitCode"] == code
        assert result["checked"] == 31 and result["matched"] == 31 - len(result["mismatches"])
    return result


def fixture(which):
    return json.loads((HERE / (which + ".json")).read_text(encoding="utf-8"))


def verify(program, reference, parent, merged):
    assert reference == fixture("reference") == merged
    assert parent == fixture("parent")
    passing = dict(reference=reference, candidate=merged)
    failing = dict(reference=reference, candidate=parent)
    after = invoke(program, passing, 0)
    before = invoke(program, failing, 1)
    assert after == invoke(program, passing, 0) and before == invoke(program, failing, 1)
    assert after["matched"] == 31 and after["candidate"] == FIXED
    assert before["matched"] == 22 and before["candidate"] == BEFORE
    assert before["mismatches"] == [x["name"] for x, y in zip(reference, parent, strict=True) if x != y]
    return {"parent": before, "merge": after}


def main(program):
    cases = invoke(program, "", 0, "--cases")
    reference = fixture("reference")
    assert [c["name"] for c in cases] == [c["name"] for c in reference]
    report = verify(program, reference, fixture("parent"), reference)
    for i, row in enumerate(reference):
        candidate = copy.deepcopy(reference)
        candidate[i]["value"] = {"changed": i}
        result = invoke(program, dict(reference=reference, candidate=candidate), 1)
        assert result["mismatches"] == [row["name"]]
    for bad in [[], reference[:-1], reference + reference[:1], reference[::-1], reference[1:2] + reference[1:],
                [dict(reference[0], extra=1)] + reference[1:], [dict(reference[0], value="unknown")] + reference[1:]]:
        invoke(program, dict(reference=reference, candidate=bad), 2)
    invoke(program, dict(reference=fixture("parent"), candidate=fixture("parent")), 2)
    valid = json.dumps(dict(reference=reference, candidate=reference))
    for malformed in ["", "{", valid + " {}", valid + " " * 262144, valid[:-1] + ',"extra":0}',
                      valid.replace('"input":', '"inpu\\u0074":0,"input":', 1)]:
        invoke(program, malformed, 2)
    invoke(program, valid, 2, "--unknown")
    print("Offline OpenCode fixture matched 22 then 31. Detected all 31 mutations and rejected 14 invalid requests.")
    assert report["parent"]["grade"]["exitCode"] == 1


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled for the offline check")
    main(Path(sys.argv[1]).resolve(strict=True))
