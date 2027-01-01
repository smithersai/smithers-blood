"""Assemble the original, reviewed pure readers at the pinned Smithers revision."""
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
    path = f"{PIN}:packages/effect-code-storage/{name}.ts"
    lines = subprocess.check_output(["git", "-C", args.checkout, "show", path], text=True).splitlines()
    return lambda start, end=None: "\n".join(lines[start - 1:end]) + "\n"


client = read("src/CodeStorage")
refs = read("src/GitRemote")
fixture = read("test/fixtures")
print(f'import {{ Effect, Exit, Schema, Option, Stream }} from "{args.effect}"')
print(read("src/internal/bounded")(17))
print(read("src/internal/redirects")(40, 40))
print(read("src/internal/responseScope")(68, 82))
print(read("src/internal/response")(23, 65))
# Schema declarations, classifications, validation, pure readers and projections only.
for start, end in [(97, 118), (125, 133), (157, 164), (174, 175), (605, 627), (633, 650),
                   (652, 657), (665, 704), (712, 757), (762, 766), (837, 859), (861, 871)]:
    print(client(start, end))
print(refs(52, 76), refs(102, 176), refs(272, 272), refs(325, 343))
print("""
const read = (_, response, max) => readAtMost(response.stream, max)
const Clock = { currentTimeMillis: Effect.succeed(0) }
""")
print("const checkMedia = (kind, response) => Effect.gen(function*(){")
print(refs(212, 222))
for name, args, start, end in [("headReply", "response", 261, 268), ("refReply", "response, wanted", 369, 376)]:
    print(f"const {name} = ({args}) => Effect.gen(function*(){{")
    print(refs(start, end))
    print("})")
print(client(789, 804))
print("const checked = (operation, response) => Effect.gen(function*(){")
print(client(829, 834))
print("const fileResponse = (response) => Effect.gen(function*(){")
print(client(914, 918))
print("const project = (operation, response, options) => Effect.gen(function*(){")
print("yield* checked(operation, response)")
for name, start, end in [("createRepo", 963, 964), ("listFiles", 1026, 1033), ("listCommits", 1100, 1112),
                         ("listBranches", 1131, 1140), ("listTags", 1153, 1158)]:
    print(f'if (operation === "{name}") {{')
    print(client(start, end))
    print("}")
print("if (operation !== 'readFile') throw Error('Unknown operation')")
print(client(1042, 1044), "yield* fileResponse(response)\n", client(1046, 1065))
print(client(900, 903))
print("const parameters = (operation, options) => {")
for name, start, end in [("listFiles", 1017, 1022), ("readFile", 908, 910),
                         ("listCommits", 1092, 1096), ("listBranches", 1124, 1126)]:
    print(f'if (operation === "{name}") return params({{')
    print(client(start, end))
    print("})")
print("return params(" + client(1150, 1150).split("params(", 1)[1].split(")", 1)[0] + ")}")
print("const plan = (options) => ({")
print(client(950, 959))
print("})")
# The upstream fixture uses only searchParams.get and Response.json in
# these branches. Substitute two pure functions on the synthetic inputs.
print("""const pageOf = (action, repo, options) => {
    const url = { searchParams: { get: name => options[name] } }
    const Response = { json: value => JSON.stringify(value) }
""")
print(fixture(188, 201), fixture(213, 225), "}")
print(Path(__file__).with_name("scenarios.ts").read_text())
