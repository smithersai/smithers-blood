"""Compile both EVALUATION.md examples in a separate zero-capability consumer."""
from pathlib import Path
from shutil import copyfile, copytree
from subprocess import run
from tempfile import TemporaryDirectory


def main():
    chain = Path(__file__).resolve().parents[1]
    packages = chain.parents[1]
    with TemporaryDirectory(prefix="ci-evaluation-consumer-") as folder:
        root = Path(folder)
        (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
        (root / "package.blood").write_text(
            'Package { name: "consumer", caps: [], deps: [Dep { name: "ci.chain" }] }\n'
        )
        for dep in [chain, packages / "canonical", packages / "targets"]:
            target = root / "packages" / dep.name
            copytree(dep / "src", target / "src")
            copyfile(dep / "package.blood", target / "package.blood")
        examples = (chain / "EVALUATION.md").read_text().split("```blood\n")[1:]
        assert len(examples) == 2
        (root / "src").mkdir()
        source = "namespace consumer;\n\n" + "\n".join(block.split("```", 1)[0] for block in examples)
        (root / "src/example.blood").write_text(source)
        for mode in ["--guard", "--asan"]:
            run(["blood", "test", "--offline", mode, "--engine", "native", "src"],
                cwd=root, check=True, timeout=240)


if __name__ == "__main__":
    main()
