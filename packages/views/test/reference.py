"""Build a separate single-dependency consumer, compare offline, or print its example."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
BASE = "packages/smithers/ui/views/src"
TEST = Path(__file__).resolve().parent
MODULES = ("Bridge", "Docs", "Home", "Interactions", "internal/bytes")


def extract(checkout):
    def source(name):
        return subprocess.check_output(
            ["git", "-C", checkout, "show", f"{REV}:{BASE}/{name}.ts"], timeout=30,
        ).decode()

    modules = {name: source(name) for name in MODULES}
    # Exclude the HTTP client and guest harness. Only the pure Docs functions
    # and the original JSON length calculation run, using Bun's UTF-8 counter.
    docs = modules["Docs"].splitlines()
    modules["Docs"] = "\n".join([docs[28], *docs[31:283]]) + "\n"
    size = modules["internal/bytes"]
    modules["internal/bytes"] = "const utf8Length = (s: string) => Buffer.byteLength(s, 'utf8')\n" + size[size.index("export const jsonLength"):]
    return {"rev": REV, "sources": modules}


def build(root):
    (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    for name in ("views", "canonical", "ui-styleguide"):
        source = TEST.parent.parent / name
        package = root / "packages" / name
        shutil.copytree(source / "src", package / "src")
        shutil.copyfile(source / "package.blood", package / "package.blood")
    app = root / "packages/consumer"
    (app / "src").mkdir(parents=True)
    (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.main"
    caps: [.Stdio]
    deps: [Dep { name: "views" }]
}
""")
    shutil.copyfile(TEST / "consumer.blood.in", app / "src/main.blood")
    readme = (TEST.parent / "README.md").read_text()
    for index, section in enumerate(readme.split("```blood\n")[1:]):
        (app / f"src/example_{index}.blood").write_text(section.split("```", 1)[0])
    binary = root / "consumer"
    subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=root, check=True, stdout=sys.stderr, timeout=90)
    subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)],
                   cwd=root, check=True, stdout=sys.stderr, timeout=120)
    return binary


def main():
    if sys.argv[1] == "--extract":
        json.dump(extract(sys.argv[2]), sys.stdout)
        return
    with tempfile.TemporaryDirectory(prefix="views-") as temporary:
        root = Path(temporary)
        binary = build(root)
        if sys.argv[1] == "--preview":
            subprocess.run([str(binary)], input=b"", cwd=root, check=True, timeout=30)
            return
        bundle = json.load(sys.stdin) if sys.argv[1] == "-" else extract(sys.argv[1])
        if bundle["rev"] != REV:
            raise ValueError("Unexpected Smithers revision")
        effect = (Path(sys.argv[2]) / "effect").resolve(strict=True)
        if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
            raise ValueError("Expected Effect 4.1.1")
        (root / "node_modules").mkdir()
        (root / "node_modules/effect").symlink_to(effect)
        (root / "internal").mkdir()
        for name in MODULES:
            (root / f"{name}.ts").write_text(bundle["sources"][name])
        shutil.copyfile(TEST / "reference.ts", root / "reference.ts")
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=root, check=True, timeout=90)


if __name__ == "__main__":
    main()
