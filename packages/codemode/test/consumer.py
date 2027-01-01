"""Compile the no-grants README consumer and check the host boundary."""
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parents[1]


def main(root):
    for name in ("chain", "chain/codemode", "codemode", "crypto", "canonical", "capability"):
        package = HERE.parent / name
        dest = root / "packages" / name
        shutil.copytree(package / "src", dest / "src")
        shutil.copy(package / "package.blood", dest)
    (root / "workspace.blood").write_text(
        'Workspace { members: [".", "packages/*", "packages/chain/codemode"], toolchain: "0.0.30" }\n'
    )
    (root / "package.blood").write_text("""Package {
    name: "report-reader"
    caps: []
    deps: [Dep { name: "codemode" }, Dep { name: "chain.codemode" }]
}
""")
    src = root / "src"
    src.mkdir()
    doc = (HERE / "README.md").read_text()
    snippet = doc.split("## Embed without host grants", 1)[1].split("```blood\n", 1)[1].split("```", 1)[0]
    (src / "read.blood").write_text(snippet + """
test "offline report" {
    let value = summary()?
    assert value.get_view("commit") is .Some(commit) && commit.as_str() == .Some("new")
}
""")
    subprocess.run(["blood", "lint", "src"], cwd=root, check=True)
    subprocess.run(["blood", "--frozen", "test", "--engine", "native", "--guard", "src"], cwd=root, check=True)
    probe = src / "provide.blood"
    probe.write_text("""namespace report_reader;

pub fn forbidden(report: str) -> std.json.Value
    needs { std.sys.Env, std.sys.Process } fails { codemode.Error } {
    provide { codemode.Runtime.Anomaly("absent") } { smithers.chain.ci.query(report, .Summary)? }
}
""")
    check = subprocess.run(["blood", "--frozen", "check"], cwd=root, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    diagnostic = check.stdout
    expected = ["codemode.Runtime.Anomaly", "does not declare capabilities", ".Env", ".Process"]
    if check.returncode == 0 or not all(part in diagnostic for part in expected):
        raise AssertionError(diagnostic)
    print("Verified offline consumer and rejected ungranted provider at compile time")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="codemode-reader-") as directory:
        main(Path(directory))
