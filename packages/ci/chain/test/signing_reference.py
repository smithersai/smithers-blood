"""Compare a standalone ci.chain consumer with the pinned pure Stage 7 functions."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

TEST = Path(__file__).resolve().parent
# Stage 7 working draft. This is a separate snapshot from the support modules.
DRAFT = {
    "Math.ts": "d1c2e7e14a41ac0e579513520735754142b3afebab47834da63943b0b8dc4558",
    "ModelProof.ts": "28cd05c62778a14fc15e3b0627fe9228d1900ee1c54202686033069f7f3df37d",
    "Proof.ts": "44b8dbc58feeb794aba84086b4a123cd05467d1c515618e87f6b5e8346125771",
    "Proof.test.ts": "f7feebeaa108239ce47f8a0646d3bd8bf14e929fd5a73ac76104854db3978893",
}
# Smithers ab9230be5db134584945d7306f01fb7b9ed36cc0 at packages/ci/src/chain.
SUPPORT = {
    "ModelCore.ts": "0c8ba3605a52f67e945d905728c0b6f0ad306f01b97fffef3796e0cec1f523b4",
    "Obligations.ts": "41c12afe4c1b43de4fe3b9942ccc031545173b9d84a573eb7ba1e3bf60951a57",
}


def stage(root, source, hashes):
    for name, expected in hashes.items():
        content = (source / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError(f"Unexpected source snapshot for {name}")
        if name != "Proof.test.ts":
            (root / name).write_bytes(content)


def build(root):
    (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    packages = TEST.parent.parent.parent
    for source in (TEST.parent, packages / "canonical", packages / "targets"):
        package = root / "packages" / source.name
        shutil.copytree(source / "src", package / "src")
        shutil.copyfile(source / "package.blood", package / "package.blood")
    app = root / "packages/consumer"
    (app / "src").mkdir(parents=True)
    (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.main"
    caps: [.Stdio]
    deps: [Dep { name: "ci.chain" }]
}
""")
    shutil.copyfile(TEST / "signing_consumer.blood.in", app / "src/main.blood")
    docs = (TEST.parent / "SIGNING.md").read_text()
    (app / "src/example.blood").write_text(docs.split("```blood\n", 1)[1].split("```", 1)[0])
    binary = root / "consumer"
    subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=root, check=True, timeout=100)
    subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)],
                   cwd=root, check=True, timeout=150)
    return binary


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Expected directories for the Stage 7 draft and pinned packages/ci")
    draft, ci = map(Path, sys.argv[1:])
    with tempfile.TemporaryDirectory(prefix="attest7-") as temporary:
        root = Path(temporary)
        stage(root, draft, DRAFT)
        stage(root, ci / "src/chain", SUPPORT)
        effect = (ci / "node_modules/effect").resolve(strict=True)
        if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
            raise ValueError("Expected Effect 4.1.1")
        (root / "node_modules").mkdir()
        (root / "node_modules/effect").symlink_to(effect)
        # Reuse just the subject and obligation. The oracle constructs rows, receipts
        # and all expected identities from these using the original TS functions.
        source = (TEST.parent / "src/proof_tests.blood").read_text()
        literals = re.findall(r'r#"(\{.*?\})"#', source, re.S)
        (root / "fixture.json").write_text(json.dumps([json.loads(item) for item in literals[:2]]))
        shutil.copyfile(TEST / "signing_reference.ts", root / "reference.ts")
        binary = build(root)
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=root, check=True, timeout=120)


if __name__ == "__main__":
    main()
