"""Emit only pure pinned protocol helpers, palette data and inert frame callbacks."""
import argparse
from pathlib import Path
import subprocess

PIN = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
parser = argparse.ArgumentParser()
parser.add_argument("checkout")
args = parser.parse_args()


def source(package, name):
    path = f"{PIN}:packages/smithers/ui/{package}/src/{name}.ts"
    return subprocess.check_output(["git", "-C", args.checkout, "show", path], text=True)


print(source("terminal-frame", "protocol"))
print(source("ui-css", "adapters/xtermCss"))
print(source("terminal-frame", "frameCss").split("\n", 1)[1])
print(source("ui-styleguide", "themes/paper").split("\n", 2)[2])
frame = source("terminal-frame", "frame").splitlines()
print("""
function onBuffer(buffer) {
  let provider, pendingLink, action
  const destination = { disabled: true, focus() {} }
  const follow = (_, url) => { action = { kind: "request", url } }
  const preview = (_, url) => { action = { kind: "confirm", url } }
  const leave = () => {}
  const term = { buffer: { active: { getLine: i => buffer[i] } },
    registerLinkProvider: value => { provider = value } }
""")
# The frame's original wrappedLine, activate and provideLinks closures.
print("\n".join(frame[103:141]))
print("\n".join(frame[197:245]))
print("""
  return {
    hits(y) {
      let rows = []
      provider.provideLinks(y, links => { rows = links?.map(({text,range}) => ({text,range})) ?? [] })
      return rows
    },
    click(trusted, url, range) {
      action = {kind:"ignore"}
      activate({ isTrusted: trusted }, url, range)
      return action
    }
  }
}
""")
print(Path(__file__).with_name("scenarios.ts").read_text())
