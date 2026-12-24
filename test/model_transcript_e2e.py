"""Check typed model events and durable message folding through the Blood CLI."""

import json
from pathlib import Path
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()


def run(events, error=None):
    wire = b"\r\n".join(json.dumps(event, ensure_ascii=False).encode() for event in events)
    result = subprocess.run([binary, "model", "transcript"], input=wire, capture_output=True, timeout=45)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


assert run([]) == {"message": {"role": "assistant", "content": [], "stopReason": "aborted"}, "usage": {}}
assert run([
    {"type": "thinking-start", "id": "t", "signature": "first"},
    {"type": "thinking-delta", "id": "t", "text": "雪"},
    {"type": "tool-call-start", "id": "a", "name": "read-only"},
    {"type": "tool-call-delta", "id": "a", "arguments": "{\"value\":"},
    {"type": "text-delta", "id": "a", "text": "different kind"},
    {"type": "thinking-start", "id": "t", "signature": ""},
    {"type": "tool-call-end", "id": "missing", "arguments": "{}"},
    {"type": "usage", "inputTokens": 10, "costUsd": 1.25e-4},
    {"type": "settle", "stopReason": "length", "responseId": "response", "itemIds": ["item"]},
    {"type": "settle", "stopReason": "stop", "responseId": "later"},
    {"type": "usage", "inputTokens": 0, "outputTokens": 6},
    {"type": "tool-result", "id": "a", "output": "provider-only result"},
]) == {
    "message": {"role": "assistant", "stopReason": "length", "responseId": "response", "itemIds": ["item"],
                "content": [{"type": "thinking", "signature": "", "text": "雪"},
                            {"type": "tool-call", "id": "a", "name": "read-only", "arguments": "{\"value\":"}]},
    "usage": {"inputTokens": 0, "outputTokens": 6, "costUsd": 1.25e-4},
}
assert run([
    {"type": "tool-call-start", "id": "q", "name": "old"},
    {"type": "usage", "inputTokens": 8},
    {"type": "settle", "stopReason": "error", "responseId": "old"},
    {"type": "retry", "code": "transport", "attempt": 1},
    {"type": "tool-call-delta", "id": "q", "arguments": "{\"sample\":"},
    {"type": "tool-call-end", "id": "q", "arguments": "{\"result\":0}"},
    {"type": "text-delta", "id": "__proto__", "text": "🚀"},
]) == {
    "message": {"role": "assistant", "stopReason": "aborted",
                "content": [{"type": "tool-call", "id": "q", "name": "unknown", "arguments": "{\"result\":0}"},
                            {"type": "text", "text": "🚀"}]},
    "usage": {},
}
for invalid in [
    {"type": "private-provider-event", "request": "never echo this value"},
    {"type": "tool-call-end", "id": "q", "arguments": None},
    {"type": "usage", "inputTokens": None},
    {"type": "settle", "stopReason": "stop", "timing": {"failedTries": [{"code": "t", "failedMs": 0, "sentMs": None}]}},
]:
    run([{"type": "text-delta", "id": "x", "text": "uncommitted"}, invalid], "invalid_provider_output")
run([{"type": "text-end", "id": "x"}] * 100001, "invalid_provider_output")
print("Assistant-message folding passed retry isolation, part collisions, settled metadata, and bounded refusal.")
