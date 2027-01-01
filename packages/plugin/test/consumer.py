"""Compile an external public consumer, then compare its output with Smithers."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def main() -> None:
    suite = Path(__file__).resolve().parent
    packages = suite.parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, nargs="?", help="pinned Smithers plugin source for differential checks")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="plugins-consumer-") as scratch:
        root = Path(scratch)
        (root / "workspace.blood").write_text(
            'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n'
        )
        shutil.copyfile(packages.parent / "package.lock", root / "package.lock")
        for name in ("plugin", "registry", "canonical"):
            dest = root / "packages" / name
            shutil.copytree(packages / name / "src", dest / "src")
            shutil.copyfile(packages / name / "package.blood", dest / "package.blood")
        (root / "package.blood").write_text("""Package {
    name: "plugin-consumer"
    entry: "plugin_consumer.main"
    caps: [.Scheduler, .Stdio]
    deps: [Dep { name: "plugin" }]
}
""")
        (root / "src").mkdir()
        shutil.copyfile(suite / "consumer.blood.in", root / "src" / "main.blood")
        examples = (suite.parent / "README.md").read_text().split("```blood\n")[1:]
        declaration, admission = (text.split("```", 1)[0] for text in examples)
        (root / "src" / "tutorial.blood").write_text(declaration + """
test "documented kernel and contribution examples" {
    let kernel = provide { std.tasks.PoolTasks } { startup()? }
    let editor = kernel.config.value().get("editor")?
    assert editor.get("readOnly")?.as_bool() == .Some(true)
    assert editor.get("theme")?.as_str() == .Some("light")
""" + admission + "}\n")
        program = root / "consumer"
        subprocess.run(["blood", "lint", "src"], cwd=root, check=True, timeout=45)
        subprocess.run(["blood", "test", "--guard", "--engine", "native", "src/tutorial.blood"],
                       cwd=root, check=True, timeout=90)
        subprocess.run(["blood", "build", "plugin_consumer.main", "--dev", "-o", str(program)],
                       cwd=root, check=True, timeout=120)
        schema = {"type": "string"}
        fixture = dict(answer=schema, navigate=schema, waits=schema, groups=[[]],
                       catalogs=[[{"name": "inspect", "version": "1", "hooks": [{"name": "config"}]}]],
                       conditions=["item.question", "item.approval"], keys=["mod+digit", "mod+mod+s"],
                       bindings=[{"selection": "$item.options[$event.i]", "id": "$item.id", "key": "$key.index"},
                                 "$item.id"])

        def invoke():
            result = subprocess.run([str(program)], cwd=root, input=json.dumps(fixture), text=True,
                                    check=True, capture_output=True, timeout=30)
            return json.loads(result.stdout)

        output = invoke()
        assert output == invoke(), "plugin admission changed after restart"
        assert output["catalogs"][0]["config"] == {"last": "inspect", "trail": "/inspect"}
        assert output["conditions"] == [True, False]
        assert output["bindings"] == [{"selection": "雪", "id": 0, "key": 3}, None]
        assert output["keys"][0] and output["keys"][1] is None
        assert output["groups"][0]["refused"] == []
        print("Plugin tutorial, configuration, predicates, bindings and restart passed")
        if args.upstream:
            subprocess.run(["bun", "--no-install", "--no-env-file", str(suite / "reference.ts"),
                            str(args.upstream.resolve()), str(program)], cwd=root, check=True, timeout=90)


if __name__ == "__main__":
    main()
