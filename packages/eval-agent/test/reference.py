"""Build an external Blood consumer and compare against the pinned offline APIs."""
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
ROOT = "packages/smithers/"
REG = ROOT + "agent/regression/"
SCORERS = ROOT + "agent/scorers/src/"
EVALS = ROOT + "agent/evals/src/"
CANON = ROOT + "flows/canonical/src/internal/"
SOURCES = {
    SCORERS: ("Binding", "Checks", "ScorerError", "internal/json", "Scorer", "Sampling", "ScoreGate"),
    EVALS: ("internal/controlCharacters", "internal/tupleKey", "internal/CanonicalJson", "internal/scorerLabel",
            "EvalError", "Suite", "CaseExecutor", "Trials", "Runner", "Baseline", "Regression", "Gate", "Report"),
    CANON: ("describe", "slotFailure", "nativeBrand", "canonicalize"),
    REG: ("agent.eval", "run", "character/score"),
}
FILES = [path + name + ".ts" for path, names in SOURCES.items() for name in names]
FILES += [REG + name for name in (
    "baseline.json", "character/example/cases", "character/example/suite.yaml", "character/example/world/world.yaml"
)]
BLOOD = ("eval-agent", "evals", "scorers", "agent", "canonical", "crypto", "database", "engine-store",
         "journal", "run-store", "plan", "model", "kernel", "keys", "capability")


def sources(repo, dest, deps):
    archive = sys.stdin.buffer.read() if repo == "-" else subprocess.check_output(
        ["git", "-C", repo, "archive", REV, "--", *FILES], timeout=30
    )
    revision = subprocess.check_output(["git", "get-tar-commit-id"], input=archive).decode().strip()
    if revision != REV:
        raise ValueError("expected a pinned Smithers archive")
    with tarfile.open(fileobj=io.BytesIO(archive)) as entries:
        for item in entries:
            if not item.isfile() or not any(item.name == path or item.name.startswith(path + "/") for path in FILES):
                continue
            if ".." in Path(item.name).parts:
                raise ValueError(item.name)
            target = dest / item.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(entries.extractfile(item).read())
    modules = dest / "node_modules"
    modules.mkdir()
    for name, version in (("effect", "4.1.1"), ("yaml", "2.9.1")):
        lib = (deps / name).resolve(strict=True)
        meta = json.loads((lib / "package.json").read_text())
        if (meta["name"], meta["version"]) != (name, version):
            raise ValueError(f"expected {name} {version}")
        (modules / name).symlink_to(lib)


def oracle(base, tester):
    # The same narrow module isolation as packages/evals/test/reference.py.
    # No package barrel, profile, subject or provider is imported. The scenario
    # declarations are used as data and no run callback is ever invoked.
    def read(name, root=EVALS):
        source = (base / (root + name + ".ts")).read_text()
        source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        source = re.sub(r'^import .*? from "[^"]+"$', "", source, flags=re.M | re.S)
        return re.sub(r"^export ", "", source, flags=re.M)

    lines = [f'import * as {name} from "effect/{name}"'
             for name in ("Cause", "Context", "Duration", "Effect", "Layer", "Option", "Schema")]

    def module(name, body, exports):
        lines.append(f"const {name} = (() => {{\n{body}\nreturn {{ {exports} }} }})()")

    lines.extend(read(name, CANON) for name in SOURCES[CANON])
    lines.append('const Digest = { canonical: canonicalize, digest: (s) => new Bun.CryptoHasher("sha256").update(s).digest("hex") }')
    lines.append(read("ScorerError", SCORERS))
    module("Json", read("internal/json", SCORERS), "lossyPath")
    module("Scorer", read("Scorer", SCORERS), "make, validate")
    module("Sampling", read("Sampling", SCORERS), "decide")
    module("Binding", read("Binding", SCORERS), "make")
    module("ScoreGate", read("ScoreGate", SCORERS), "combine, grade, expectScores")
    lines.append("const { combine, grade, expectScores } = ScoreGate")
    lines.extend(read(name) for name in SOURCES[EVALS][:5])
    module("Suite", read("Suite"), "make")
    module("Cases", read("CaseExecutor"), "CaseExecutor, make")
    lines.append("const {CaseExecutor} = Cases")
    module("Trials", read("Trials"), "summarize, aggregate")
    module("RunnerModule", read("Runner"), "Runner, run")
    module("Baseline", read("Baseline"), "write, load, fromRun")
    module("Regression", read("Regression"), "compare")
    module("Gate", read("Gate"), "check, ciGrade")
    module("Report", read("Report"), "json, markdown")
    module("Checks", read("Checks", SCORERS),
           "length, words, links, questions, requiredLinks, linkedReferences, barePaths, opener, truncated, "
           "includes, excludes, leakage, count, scorer, all")
    module("Character", read("character/score", REG), "score, emissions")
    module("Agent", read("agent.eval", REG).split("const executor:")[0],
           "name, cases, bindings, scoring, target, suite")
    program = read("run", REG).split("if (import.meta.main)")[0]
    program = program.split("const evalRunHostLayer =")[0] + "const at =" + program.split("const at =", 1)[1]
    lines.append("""const executable = (executor) => {
        const CaseExecutor = Cases, AgentSuite = {...Agent, executor}, Runner = RunnerModule
        const EvalError = {EvalError: EvaluationError}
    """ + program + "\nreturn { program, EvalRunHost } }")
    lines.append("const EvaluationError = EvalError")
    lines.append(tester.read_text())
    (base / "reference.ts").write_text("\n".join(lines))


def main():
    test = Path(__file__).resolve().parent
    packages = test.parent.parent
    with tempfile.TemporaryDirectory(prefix="eval-agent-") as scratch:
        base = Path(scratch)
        sources(sys.argv[1], base, Path(sys.argv[2]))
        assert (base / REG / "baseline.json").read_bytes() == (test / "baseline.json").read_bytes()
        oracle(base, test / "reference.ts")
        root = base / "blood"
        app = root / "packages" / "evaluation"
        (app / "src").mkdir(parents=True)
        (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
        shutil.copyfile(packages.parent / "package.lock", root / "package.lock")
        for name in BLOOD:
            dest = root / "packages" / name
            shutil.copytree(packages / name / "src", dest / "src")
            shutil.copyfile(packages / name / "package.blood", dest / "package.blood")
        (app / "package.blood").write_text("""Package {
    name: "evaluation"
    entry: "evaluation.main"
    caps: [.Stdio, .Scheduler]
    deps: [Dep { name: "eval-agent", caps: [.Scheduler] }, Dep { name: "evals" }, Dep { name: "scorers" }, Dep { name: "agent" }]
}
""")
        shutil.copyfile(test / "consumer.blood.in", app / "src" / "main.blood")
        readme = (test.parent / "README.md").read_text()
        for index, section in enumerate(readme.split("```blood\n")[1:]):
            (app / "src" / f"example_{index}.blood").write_text(section.split("```", 1)[0])
        binary = root / "consumer"
        subprocess.run(["blood", "lint", "packages/evaluation/src"], cwd=root, check=True, timeout=60)
        subprocess.run(["blood", "build", "evaluation.main", "--dev", "-o", str(binary)],
                       cwd=root, check=True, timeout=180)
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=base, check=True, timeout=120)


if __name__ == "__main__":
    if sys.argv[1:] == ["--files"]:
        print("\n".join(FILES))
    else:
        main()
