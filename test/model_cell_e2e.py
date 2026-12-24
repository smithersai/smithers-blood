"""Check that only a settled assistant's complete Blood fences become a cell."""

import json
from pathlib import Path
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()


def project(text=None, stop="stop", *, events=(), error=None):
    records = []
    if text is not None:
        records.append({"type": "text-delta", "id": "reply", "text": text})
    records.extend(events)
    if stop is not None:
        records.append({"type": "settle", "stopReason": stop})
    wire = b"\n".join(json.dumps(event).encode() for event in records)
    result = subprocess.run([binary, "model", "cell"], input=wire, capture_output=True, timeout=15)
    if error:
        assert result.returncode == 1 and not result.stdout and json.loads(result.stderr) == {"error": error}, result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


first = "namespace cell;"
second = "pub fn main() -> u8 { 0 }"
reply = f"Notes\n```blood\n{first}\n```\n```Blood filename=main.blood\n{second}\n``` \t\n```blood\n{first}\n```"
assert project(reply) == {"source": first + "\n\n" + second, "blocks": 3}
# A Blood-looking opener inside an earlier ignored fence does not escape it.
assert project("```text\n```blood\nnever\n```\n" + reply) == project(reply)
assert project("```blood\r\n" + first + "\r\n```\r\n") == {"source": first + "\r", "blocks": 1}
assert project(events=[
    {"type": "thinking-delta", "id": "reasoning", "text": "```blood\nprivate fixture\n```"},
    {"type": "tool-call-delta", "id": "proposal", "arguments": "```blood\nignored\n```"},
    {"type": "text-start", "id": "a"},
    {"type": "text-delta", "id": "a", "text": "```blood"},
    {"type": "text-delta", "id": "b", "text": first},
    {"type": "text-delta", "id": "c", "text": "```"},
]) == {"source": first, "blocks": 1}

project(reply, "length", error="output_truncated")
project(reply, "content-filter", error="output_truncated")
project(reply, None, error="model_failed")
project(reply, "aborted", error="model_failed")
project(reply, "error", error="model_failed")
project(reply + "\n```blood\n" + second, error="output_truncated")
project("\n```javascript\n" + second + "\n```", error="no_cell")
project("```blood\n\n```", error="no_cell")
project("```blood\na\u0000b\n```", error="invalid_source")
project("```blood\na\n```\n" * 257, error="limit_exceeded")
assert project("```blood\n" + "x" * 65536 + "\n```") == {"source": "x" * 65536, "blocks": 1}
project("```blood\n" + "x" * 65537 + "\n```", error="limit_exceeded")

print("Settled assistant text projected exact Blood fences; truncated, ignored, and oversized cells were refused.")
