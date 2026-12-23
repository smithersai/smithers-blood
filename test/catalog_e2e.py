"""Drive the compiled replay command with independently produced JSON."""

import json
from pathlib import Path
from random import Random
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()


def run(pages, status=0, error=None):
    raw = pages if isinstance(pages, bytes) else json.dumps(pages, ensure_ascii=False).encode()
    result = subprocess.run([binary, "catalog", "replay"], input=raw, capture_output=True, timeout=8)
    assert result.returncode == status, (result.returncode, result.stderr[:500])
    if status == 0:
        assert result.stderr == b"", result.stderr
        return json.loads(result.stdout)
    assert result.stdout == b"" and result.stderr.decode().strip() == error, (result.stdout[:500], result.stderr)
    return None


warning = {"code": "retired_root", "path": "/old", "message": "Old project configuration", "name": "first"}
first = {
    "page": {
        "_tag": "flows",
        "items": [{"flowId": "sow", "description": "雪", "inputSchema": {"type": "string"}},
                  {"flowId": "system/internal", "description": "hidden"}],
        "warnings": [{**warning, "cause": {"message": "Fixture internals"}}],
        "nextCursor": "",
    }
}
second = {
    "cursor": "",
    "page": {
        "_tag": "flows",
        "items": [{"flowId": "harvest", "description": "Collect", "inputSchema": None},
                  {"flowId": "ship", "description": "Deliver"}],
        "warnings": [{**warning, "name": "second"}],
    },
}
assert run([second, first]) == {
    "_tag": "flows",
    "items": [first["page"]["items"][0], *second["page"]["items"]],
    "warnings": [warning],
}
run([first], 1, "Unavailable")
run([first, first], 1, "InvalidInput")
run(b"malformed", 1, "InvalidInput")
run(b" " * (16 * 1024 * 1024 + 1), 1, "ResourceLimitError")
run([first, {"cursor": "", "page": {**second["page"], "nextCursor": ""}}], 1,
    "UnsupportedError: repeated catalog cursor")
run([{"page": {"_tag": "runs", "items": []}}], 1, "UnsupportedError: unexpected catalog page")


# The fixture producer keeps the logical page order before shuffling records.
# Its oracle independently projects those pages as the pinned command does.
random = Random(22417)
for trial in range(64):
    recording = []
    expected_items = []
    expected_warnings = {}
    cursor = None
    count = random.randint(1, 6)
    for index in range(count):
        page = {"_tag": "flows", "items": [], "warnings": []}
        for row_number in range(random.randint(0, 6)):
            prefix = "system/" if random.randrange(3) == 0 else ""
            row = {"flowId": f"{prefix}build/{index}/{row_number}", "description": f"{trial} 雪"}
            if random.randrange(3) != 0:
                row["inputSchema"] = random.choice([None, True, {"anyOf": [{"type": "string"}, {"type": "null"}]}])
            page["items"].append(row)
            if not prefix:
                expected_items.append(row)
        for _ in range(random.randint(0, 6)):
            path = f"/retired/{random.randrange(8)}"
            public = {"code": "retired_root", "path": path, "message": "Old root", "name": f"page-{index}"}
            page["warnings"].append({**public, "cause": ["fixture internal detail"]})
            expected_warnings.setdefault(path, public)
        record = {"page": page}
        if cursor is not None:
            record["cursor"] = cursor
        recording.append(record)
        if index + 1 < count:
            cursor = f"{trial}/next:{index + 1}"
            page["nextCursor"] = cursor
    random.shuffle(recording)
    expected = {"_tag": "flows", "items": expected_items}
    if expected_warnings:
        expected["warnings"] = list(expected_warnings.values())
    assert run(recording) == expected, trial

print("Catalog replay passed seven fixed fixtures and 64 generated fixtures (seed 22417).")
