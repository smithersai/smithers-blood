"""Render the pinned upstream HTTP event suite for an installed, offline Bun and Effect."""

from pathlib import Path
import re
from subprocess import check_output
import sys

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
ROOT = Path(sys.argv[1])


def source(path):
    text = check_output(
        ["git", "-C", ROOT, "show", f"{REV}:packages/smithers/{path}.ts"], text=True
    )
    # Flatten only local imports into the closure in this file. The event
    # suite supplies Effect's own in-memory HttpClient.make implementation.
    return re.sub(r"^import [^;]*? from \"[^\"]+\"\n", "", text, flags=re.M)


def module(name, names):
    body = source("mcp/src/internal/" + name)
    body = re.sub("^export ", "", body, flags=re.M)
    print(f"const {name} = (() => {{\n{body}\nreturn {{ {names} }} }})()")


print("""
import { describe, expect, it } from "bun:test"
import { Schema, Cause, Context, Deferred, Effect, Exit, Option, Result, Stream, Tracer } from "effect"
import * as HttpClient from "effect/http/HttpClient"
import * as HttpClientRequest from "effect/http/HttpClientRequest"
import * as HttpClientResponse from "effect/http/HttpClientResponse"
import * as Headers from "effect/http/Headers"
import * as FetchHttpClient from "effect/http/FetchHttpClient"
const KernelHttpClient = { fromHttpClientError: () => Option.none() }
const DiagnosticReporter = { make: () => Effect.succeed(() => {}) }
""")
print(source("flows/canonical/src/Record"))
print(source("mcp/src/McpError"))
module("Limits", "protocolError, isPositiveInteger, checkPositiveIntegers")
module("JsonLimits", "checkParsed, freezeParsed, maxDepth")
module("Rpc", "encode, parseFrame, classify")
module("Transport", "defaultRequestTimeoutMs, defaultMaxFrameBytes, defaultMaxOutboundFrameBytes, "
       "replyError, lines, closed, timeout, cancellationReason")
module("HttpTransport", "connect")
suite = source("mcp/test/HttpEventStream.test")
marker = '  it.each(cases)'
assert suite.count(marker) == 1
comparison = """
  it("matches the ten Blood event-stream inputs byte for byte", () => {
    const frames = cases.map(([, build]) => build({id: 3}))
    expect(new Bun.CryptoHasher("sha256").update(JSON.stringify(frames)).digest("hex")).toEqual("08d3337cf9320cf30c466358ab23d8ee9ed8fb91740bdeda113b59c65b9f5e8b")
  })
"""
print(suite.replace(marker, comparison + marker))
