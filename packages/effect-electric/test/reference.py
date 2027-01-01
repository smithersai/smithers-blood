"""Link only reviewed transport-free modules from the pinned Smithers tree."""
import argparse
from pathlib import Path
import re
import subprocess

PIN = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
parser = argparse.ArgumentParser()
parser.add_argument("checkout")
parser.add_argument("--effect", default="effect")
args = parser.parse_args()
if not re.fullmatch(r"[a-zA-Z0-9./_@-]+", args.effect):
    parser.error("Invalid Effect import")


def read(name):
    return subprocess.check_output(
        ["git", "-C", args.checkout, "show", f"{PIN}:packages/effect-electric/src/{name}.ts"],
        text=True,
    )


def link(name):
    body = re.sub(r"^import [^\n]+$", "", read(name), flags=re.M)
    body = re.sub(r"^export ", "", body, flags=re.M)
    assert not re.search(r"^(import|export)\b", body, re.M)
    return body


http = ("effect/http/HttpServerResponse" if args.effect == "effect" else
        args.effect.removesuffix("index.js") + "http/HttpServerResponse.js")
print(f'import * as HttpServerResponse from "{http}"')
print('import { Cause, Clock, Data, Duration, Effect, Exit, Latch, Schedule, Schema, Option, Stream, Result }'
      f' from "{args.effect}"')
source = read("ShapeSource")
print(source[source.index("export class RequestFailed"):source.index("export interface Source")])
print(link("internal/Batch"))
print("const SyncPolicy = (() => {")
print(link("SyncPolicy"))
print("return { retryAfterMs, defaultPolicy, respectingRetryAfter } })()")
print(link("internal/Request"))
print(link("internal/Response"))
print(Path(__file__).with_name("scenarios.ts").read_text())
