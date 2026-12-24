"""Exercise the native Anthropic encoder before any credentials or transport are supplied."""

import json
from pathlib import Path
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()
model = "claude-opus-4-6"


def text(value):
    return {"type": "text", "text": value}


def assistant(stop, *parts):
    return {"role": "assistant", "stopReason": stop, "content": list(parts)}


def call(id, name, arguments="{}"):
    return {"type": "tool-call", "id": id, "name": name, "arguments": arguments}


def result(id, content, names=()):
    return {"role": "tool", "content": [
        {"type": "tool-result", "toolCallId": id, "content": content, "addedToolNames": list(names)},
    ]}


def user(value):
    return {"role": "user", "content": [text(value)]}


def tool(name, **attrs):
    return {"name": name, "description": name, "parameters": {"type": "object"}, **attrs}


def encode(overrides=None, *, native=False, rejected=False, raw=None):
    request = {"modelId": model, "system": [], "messages": [user("start")], "tools": [], "params": {}}
    request.update(overrides or {})
    command = [binary, "model", "anthropic-request"] + (["--native-deferred"] if native else [])
    response = subprocess.run(command, input=json.dumps(request).encode() if raw is None else raw,
                              capture_output=True, timeout=15)
    if rejected:
        assert response.returncode == 1 and not response.stdout and response.stderr == b"invalid_request\n", response
        return
    assert response.returncode == 0 and not response.stderr, response
    return response.stdout, json.loads(response.stdout)


cache = {"cache_control": {"type": "ephemeral"}}
_, basic = encode()
assert basic == {"model": model, "max_tokens": 128000, "stream": True,
                 "messages": [{"role": "user", "content": [{**text("start"), **cache}]}]}

catalog = [tool("activate", loader=True), tool("Search", deferred=True), tool("SEARCH"), tool("Read", deferred=True)]
transcript = [user(""), user("cache this"), assistant("error", call("ignored", "activate", "[")),
              result("ignored", "never run"), assistant("tool-calls", text(""),
              {"type": "thinking", "text": "signed", "signature": "signature🚀"},
              {"type": "thinking", "text": "redacted", "signature": "redacted:opaque"}, call("loader", "activate")),
              result("loader", "This is tool output", [" Search ", "SEARCH", "read", "unlisted"]), user("uncached")]
request = {"messages": transcript, "tools": catalog, "cacheBoundary": 3, "params": {"reasoningEffort": "xhigh"}}
wire, native = encode(request, native=True)
assert encode(request, native=True)[0] == wire
assert native["output_config"] == {"effort": "high"} and native["thinking"] == {"type": "adaptive"}
assert native["tools"] == [
    {"name": "activate", "description": "activate", "input_schema": {"type": "object"}, **cache},
    {"name": "Search", "description": "Search", "input_schema": {"type": "object"}, "defer_loading": True},
    {"name": "Read", "description": "Read", "input_schema": {"type": "object"}, "defer_loading": True},
]
assert native["messages"] == [
    {"role": "user", "content": [{**text("cache this"), **cache}]},
    {"role": "assistant", "content": [{"type": "thinking", "thinking": "signed", "signature": "signature🚀"},
        {"type": "redacted_thinking", "data": "opaque"}, {"type": "tool_use", "id": "loader", "name": "activate", "input": {}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "loader", "content": [
        {"type": "tool_reference", "tool_name": "Search"}, {"type": "tool_reference", "tool_name": "Read"},
        text("This is tool output")]}]},
    user("uncached"),
]
_, portable = encode(request)
assert [entry["name"] for entry in portable["tools"]] == ["activate", "Search", "Read"]
assert portable["messages"][2]["content"][0]["content"] == "This is tool output"
_, disabled = encode({**request, "toolChoice": "none", "system": [text("prefix")]}, native=True)
assert "tools" not in disabled and disabled["system"] == [{**text("prefix"), **cache}]
_, truncated = encode({"messages": [user("start"), assistant("length", text("partial"), call("ignored", "x", "["))]})
assert truncated["messages"][1]["content"] == [{**text("partial"), **cache}]
_, budget = encode({"modelId": "unknown-model", "params": {"thinkingBudget": 4096, "stopSequences": []}})
assert budget["max_tokens"] == 8192 and budget["thinking"]["budget_tokens"] == 4096 and "stop_sequences" not in budget
encode({"modelId": "claude-sonnet-5-2-20261201", "params": {"temperature": 0.1}}, rejected=True)
encode({"messages": [user(""), assistant("stop", text("assistant first"))]}, rejected=True)
encode({"messages": [user("start"), assistant("tool-calls", call("a", "x", '{"n":[1e500]}'))]}, rejected=True)
encode({"tools": [{**tool("bad"), "parameters": [1]}]}, rejected=True)
encode({"params": {"maxTokens": None}}, rejected=True)
encode(raw=b" " * (8 * 1024 * 1024 + 1), rejected=True)

print("Anthropic request lowering passed native cache, budgets, tool replay, and refusal fixtures.")
