"""Offline differential for the pure build infrastructure contracts."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
BASE = "packages/smithers/build/infra"


def extract(checkout):
    # Only the declarations under comparison. Never import the entry point,
    # process runner, remote clients, real filesystem or credential providers.
    def lines(module, *spans):
        text = subprocess.check_output(
            ["git", "-C", checkout, "show", f"{REV}:{BASE}/{module}.ts"], timeout=30
        ).decode().splitlines()
        return "\n".join(line for lo, hi in spans for line in text[lo - 1:hi]) + "\n"

    deploy = "scripts/deploy"
    topology = "scripts/remote-state"
    return "".join([
        f"// Smithers {REV}\n",
        'import { Config, Effect, Schema, SchemaIssue } from "effect"\n',
        lines("worker/sandbox-instances", (1, 57)),
        "const cacheCredentialBindings = {}, sandboxToken = undefined\n",
        lines("deployment", (22, 25), (38, 38), (53, 53), (63, 63), (85, 85), (135, 135),
              (152, 199), (380, 501), (522, 525), (546, 670), (679, 736)),
        lines(topology, (132, 132), (142, 145), (167, 167), (484, 487), (509, 566), (1039, 1055)),
        "export { renderSnapshot, stageSnapshots }\n",
        lines(topology, (122, 122), (155, 155), (165, 165), (168, 168), (957, 963), (1057, 1057)),
        "export async function migration(objects) {\n",
        "const read = async key => Object.hasOwn(objects, key) ? {body: objects[key]} : undefined\n",
        lines(topology, (1110, 1131), (1151, 1156)),
        "export async function restoration(objects) {\n",
        "const read = async key => Object.hasOwn(objects, key) ? {body: objects[key]} : undefined\n",
        lines(topology, (1220, 1243), (1259, 1260)),
        "export function invoke(args, config, hasSandbox) {\n",
        "const ambientEnvironment = () => ({ USER: config.user, USERNAME: config.username })\n",
        lines(deploy, (157, 176), (205, 251)).removeprefix("export "),
        "const invocation = invocationOf(args)\n",
        lines(deploy, (444, 455)),
        "return invocation\n}\n",
        "export function planRestore(local, body) {\n",
        lines(topology, (584, 584), (586, 608)),
        "return { removeFiles: local.files, removeDirectories: directories.sort((a, b) => b.length - a.length), writeFiles: files }\n}\n",
        lines("worker/protocol", (240, 240), (248, 248), (256, 256), (265, 265)),
        lines("worker/test/MemoryStores", (15, 170)),
        "export async function marker(holders) {\n",
        lines("scripts/state-ownership", (42, 48)),
        """
let position = -1
const process = {pid: 42}
const errorCode = error => error.code
const NodePath = {join: (...parts) => parts.join("/")}
const holderAlive = () => holders[position] !== "Gone"
const Fs = {
  writeFile: async () => {
    if ((holders[++position] ?? "Missing") !== "Missing") throw {code: "EEXIST"}
  },
  readFile: async () => {
    if (holders[position] === "Vanished") throw {code: "ENOENT"}
    return holders[position] === "Unknown" ? "?" : "1"
  },
  rm: async () => {},
}
""",
        lines("scripts/state-ownership", (104, 132)),
        'await acquirePidFile("/virtual")\n}\n',
    ])


def main():
    test = Path(__file__).resolve().parent
    if sys.argv[1] == "--extract":
        sys.stdout.write(extract(sys.argv[2]))
        return
    source = sys.stdin.read() if sys.argv[1] == "-" else extract(sys.argv[1])
    if not source.startswith(f"// Smithers {REV}\n"):
        raise ValueError("Unexpected Smithers revision")
    effect = (Path(sys.argv[2]) / "effect").resolve(strict=True)
    if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
        raise ValueError("Expected Effect 4.1.1")
    with tempfile.TemporaryDirectory(prefix="infraplan-") as temporary:
        root = Path(temporary)
        (root / "upstream.ts").write_text(source)
        (root / "node_modules").mkdir()
        (root / "node_modules/effect").symlink_to(effect)
        shutil.copyfile(test / "reference.ts", root / "reference.ts")
        app = root / "packages/consumer"
        (app / "src").mkdir(parents=True)
        (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
        for name in ("build-infra", "canonical"):
            source = test.parent.parent / name
            package = root / "packages" / name
            shutil.copytree(source / "src", package / "src")
            shutil.copyfile(source / "package.blood", package / "package.blood")
        (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.main"
    caps: [.Stdio]
    deps: [Dep { name: "build-infra" }]
}
""")
        shutil.copyfile(test / "consumer.blood.in", app / "src/main.blood")
        readme = (test.parent / "README.md").read_text()
        for index, section in enumerate(readme.split("```blood\n")[1:]):
            (app / f"src/example_{index}.blood").write_text(section.split("```", 1)[0])
        binary = root / "consumer"
        subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=root, check=True, timeout=90)
        subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)],
                       cwd=root, check=True, timeout=120)
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=root, check=True, timeout=90)


if __name__ == "__main__":
    main()
