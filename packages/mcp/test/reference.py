"""Emit the pinned Smithers implementation with a deterministic no-I/O transport."""

from pathlib import Path
import re
from subprocess import check_output
import sys

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
REPO = Path(sys.argv[1])
BASE = "packages/smithers"


def read(name, package="mcp"):
    path = f"{BASE}/{package}/src/{name}.ts"
    source = check_output(["git", "-C", REPO, "show", f"{REV}:{path}"], text=True)
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    source = re.sub(r"^import .*$", "", source, flags=re.M)
    source = source.replace("= <A>(", "= <A,>(").replace("= <E>(", "= <E,>(")
    return re.sub("^export ", "", source, flags=re.M)


def module(name, exports, package="mcp", filename=None):
    text = read(filename or name, package)
    print(f"const {name} = (() => {{\n{text}\nreturn {{ {exports} }} }})()")


for lib in ["Effect", "Exit", "Result", "Schema", "Scope"]:
    print(f'import * as {lib} from "effect/{lib}"')
print(read("Record", "flows/canonical"))
print(read("McpError"))
module("Capability", "Action", "flows/capability", "Action")
module("RemoteText", "visible", filename="internal/RemoteText")
module("JsonLimits", "checkParsed, freezeParsed, maxDepth", filename="internal/JsonLimits")
module("Limits", "protocolError, checkPositiveIntegers", filename="internal/Limits")
module("Rpc", "encode, parseFrame, classify", filename="internal/Rpc")
module("Transport", "defaultRequestTimeoutMs, defaultMaxFrameBytes, defaultMaxOutboundFrameBytes, replyError",
       filename="internal/Transport")
# Only the process/HTTP edge and the consumers of the binding declaration
# are replaced. No server command, environment or credentials are read.
print("""
let fixture
const StdioTransport = { connect: () => Effect.succeed(fixture), defaultQueueCapacity: 64, defaultMaxStderrBytes: 16384 }
const HttpTransport = { defaultMaxEventStreamBytes: 16777216, defaultMaxServerRequests: 32 }
const DiagnosticReporter = { make: () => Effect.succeed(() => {}) }
const Effects = { make: options => options }
const FlowBinding = {
  make: ({flow, inputDocument}) => {
    const {name, description, effects, capabilities} = flow
    return {flow: {name, description, effects, capabilities}, inputDocument}
  },
  source: (name, bindings) => ({name, bindings})
}
""")
module("McpClient", "connect, supportedProtocolVersions")
module("McpFlows", "mcp, connected")
print(Path(__file__).with_name("scenarios.ts").read_text())
