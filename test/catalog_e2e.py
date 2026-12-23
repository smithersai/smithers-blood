"""Drive the compiled replay command with independently produced JSON."""

import json
from pathlib import Path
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
print("Catalog replay passed seven native executable fixtures.")
