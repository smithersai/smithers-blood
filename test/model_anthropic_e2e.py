"""Exercise the Anthropic SSE adapter and durable transcript together."""

import json
from pathlib import Path
import select
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()


def wire(events):
    return b"".join(b"data: " + json.dumps(event, ensure_ascii=False).encode() + b"\r\n\r\n" for event in events)


def native(events, error=None):
    result = subprocess.run([binary, "model", "anthropic"], input=wire(events), capture_output=True, timeout=15)
    assert result.returncode == (int(error is not None)), result
    assert result.stderr == (error.encode() + b"\n" if error else b""), result
    return [json.loads(line) for line in result.stdout.splitlines()]


def transcript(events):
    body = b"\n".join(json.dumps(event, ensure_ascii=False).encode() for event in events)
    result = subprocess.run([binary, "model", "transcript"], input=body, capture_output=True, timeout=15)
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


# Independent cumulative counters may arrive on either start or delta.
partial = native([
    {"type": "message_start", "message": {"usage": {"input_tokens": None}}},
    {"type": "message_delta", "usage": {"input_tokens": 10, "cache_read_input_tokens": 4}},
    {"type": "message_delta", "usage": {"input_tokens": None, "cache_creation_input_tokens": 2, "output_tokens": 7}},
    {"type": "message_delta", "usage": {"input_tokens": 0, "cache_read_input_tokens": 0}},
    {"type": "message_stop"},
])
assert partial[0] == {"type": "usage"}, partial
assert partial[1]["inputTokens"] == partial[1]["totalTokens"] == 14
assert partial[2] == {"type": "usage", "inputTokens": 16, "outputTokens": 7, "cachedInputTokens": 4,
                      "cacheWriteTokens": 2, "totalTokens": 23}
assert partial[3]["inputTokens"] == 2 and partial[3]["totalTokens"] == 9
for invalid in [{"output_tokens": None}, {"input_tokens": "10"}]:
    assert native([{"type": "message_delta", "usage": invalid}], "invalid_provider_output") == []
    assert native([{"type": "message_start", "message": {"usage": invalid}}], "invalid_provider_output") == []


def start(index, block):
    return {"type": "content_block_start", "index": index, "content_block": block}


def delta(index, kind, **body):
    return {"type": "content_block_delta", "index": index, "delta": {"type": kind, **body}}


def stop(index):
    return {"type": "content_block_stop", "index": index}


def terminal(reason):
    return [{"type": "message_delta", "delta": {"stop_reason": reason}}, {"type": "message_stop"}]


valid = [
    {"type": "message_start", "message": {"id": "fixture-response", "usage": {
        "input_tokens": 10, "cache_read_input_tokens": 4, "cache_creation_input_tokens": 5,
        "output_tokens": 0, "service_tier": "priority",
    }}},
    start(0, {"type": "thinking", "signature": "", "thinking": "prefix"}),
    delta(0, "thinking_delta", thinking="🚀"),
    delta(0, "signature_delta", signature="segment1"),
    delta(0, "signature_delta", signature="segment2"),
    stop(0),
    start(1, {"type": "text", "text": "start"}),
    delta(1, "text_delta", text=" and done"),
    start(2, {"type": "tool_use", "id": "read", "name": "fixture"}),
    delta(2, "input_json_delta", partial_json="{\"path\":"),
    delta(2, "input_json_delta", partial_json="\"relative\"}"),
    {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 7}},
    {"type": "message_stop"},
    {"type": "error", "error": {"type": "api_error"}},
]
events = native(valid)
assert events[0] == {"type": "usage", "inputTokens": 19, "outputTokens": 0, "cachedInputTokens": 4,
                     "cacheWriteTokens": 5, "totalTokens": 19}
assert events[-3:] == [
    {"type": "tool-call-end", "id": "read", "arguments": "{\"path\":\"relative\"}"},
    {"type": "text-end", "id": "text-1"},
    {"type": "settle", "stopReason": "tool-calls", "responseId": "fixture-response", "servedTier": "priority"},
]
assert transcript(events) == {
    "message": {"role": "assistant", "stopReason": "tool-calls", "responseId": "fixture-response",
                "content": [{"type": "thinking", "text": "prefix🚀", "signature": "segment1segment2"},
                            {"type": "text", "text": "start and done"},
                            {"type": "tool-call", "id": "read", "name": "fixture",
                             "arguments": "{\"path\":\"relative\"}"}]},
    "usage": {"inputTokens": 19, "outputTokens": 7, "cachedInputTokens": 4, "cacheWriteTokens": 5, "totalTokens": 26},
}

for invalid in ["[]", "null", "{\"n\":1e999}", "{\"dangling\":"]:
    partial = [start(0, {"type": "tool_use", "id": "partial", "name": "fixture"}),
               delta(0, "input_json_delta", partial_json=invalid), stop(0)]
    refused = native(partial + terminal("tool_use"), error="invalid_provider_output")
    assert [event["type"] for event in refused] == ["tool-call-start", "tool-call-delta"]
    for reason, status in [("max_tokens", "length"), ("refusal", "content-filter")]:
        saved = native(partial + terminal(reason))
        assert saved[-2] == {"type": "tool-call-end", "id": "partial", "arguments": invalid}
        assert saved[-1]["stopReason"] == status
        assert transcript(saved)["message"]["content"][0]["arguments"] == invalid

assert native([start(0, {"type": "tool_use", "id": "empty", "name": "fixture"}), stop(0), *terminal("end_turn")])[1] == {
    "type": "tool-call-end", "id": "empty", "arguments": "{}",
}
pending = [start(0, {"type": "tool_use", "id": "halt", "name": "fixture"}),
           delta(0, "input_json_delta", partial_json="{\"incomplete\":")]
assert transcript(native(pending)) == {"message": {"role": "assistant", "stopReason": "aborted", "content": [
    {"type": "tool-call", "id": "halt", "name": "fixture", "arguments": "{\"incomplete\":"},
]}, "usage": {}}
# EOF after a stopped partial call closes active blocks first, then each
# earlier partial call once, without manufacturing a successful settlement.
halted = native(pending + [stop(0), start(1, {"type": "tool_use", "id": "open", "name": "fixture"}),
                           delta(1, "input_json_delta", partial_json="{}")])
assert [e for e in halted if e["type"] == "tool-call-end"] == [
    {"type": "tool-call-end", "id": "open", "arguments": "{}"},
    {"type": "tool-call-end", "id": "halt", "arguments": '{"incomplete":'},
]
assert all(e["type"] != "settle" for e in halted)
assert native([start(0, {"type": "tool_use", "name": "no id"})], error="invalid_provider_output") == []
assert native([{"type": "error", "error": {"type": "overloaded_error", "message": "private diagnostic"}}],
              error="rate_limited") == []

# Misclassifying an oversized request as generic input failure prevents
# context compaction. A funding limit also takes priority over a retry.
for kind, message, code in [
    ("invalid_request_error", "request exceeds the available context size", "context_overflow"),
    ("exceed_context_size_error", "input refused", "context_overflow"),
    ("invalid_request_error", "exceeds the available tool count", "invalid_request"),
    ("rate_limit_error", "billingHardLimit", "quota_exceeded"),
    ("overloaded_error", "permissionDenied", "authentication"),
]:
    interrupted = [start(0, {"type": "text", "text": "visible"}),
                   {"type": "error", "error": {"type": kind, "message": message}}, {"type": "message_stop"}]
    assert native(interrupted, error=code) == [
        {"type": "text-start", "id": "text-0"},
        {"type": "text-delta", "id": "text-0", "text": "visible"},
    ]

proc = subprocess.Popen([binary, "model", "anthropic"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE)
try:
    proc.stdin.write(wire([start(0, {"type": "text"})]))
    proc.stdin.flush()
    readable, _, _ = select.select([proc.stdout], [], [], 10)
    assert readable and json.loads(proc.stdout.readline()) == {"type": "text-start", "id": "text-0"}
    proc.stdin.write(wire(terminal("end_turn")))
    proc.stdin.flush()
    assert proc.wait(10) == 0
    assert [json.loads(line) for line in proc.stdout.read().splitlines()] == [
        {"type": "text-end", "id": "text-0"}, {"type": "settle", "stopReason": "stop"},
    ]
    assert proc.stderr.read() == b""
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait(5)
    proc.stdin.close()
    proc.stdout.close()
    proc.stderr.close()

print("Anthropic SSE streamed normalized events, closed only valid live tools, and preserved interrupted evidence.")
