"""Exercise the installed local catalog against real directory descriptors."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()


def run(root, status=0, error=None):
    result = subprocess.run(
        [binary, "ls", "--flow-root", root, "--json"],
        capture_output=True, timeout=12,
    )
    assert result.returncode == status, (result.returncode, result.stderr[:500])
    if status == 0:
        assert not result.stderr, result.stderr
        return json.loads(result.stdout)
    assert not result.stdout and result.stderr.decode().strip() == error, result.stderr
    return None


def entry(root, name, contents, filename="flow.mdx"):
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    path.write_text(contents, encoding="utf-8")
    return path


def quick_start(readme):
    """The README's first shell block without the commands that build the binary."""
    section = readme.split("\n## Build and try it\n", 1)[1]
    block = section.split("```sh\n", 1)[1].split("\n```", 1)[0]
    lines = block.splitlines()
    toolchain = [line for line in lines if line.startswith("blood ")]
    assert toolchain[0] == "blood pkg fetch", toolchain
    return "\n".join(line for line in lines if line not in toolchain)


with tempfile.TemporaryDirectory(prefix="smithers-blood-discovery-") as temp:
    project = Path(temp).resolve()
    root = project / "flows"
    root.mkdir()
    secret = "must never appear in discovery errors"
    good = "---\ndescription: usable\n---\n"
    entry(root, ".", good)
    entry(root, "z-good", "\ufeff---\r\nname: wrong\r\ndescription: >-\r\n  folded\r\n  line\r\n--- \t\r\n")
    entry(root, "a/inner", "---\ndescription: '雪'\n---\n" + secret)
    entry(root, "long", "---\ndescription: " + "🚀" * 1025 + "\n---")
    entry(root, "missing", "---\nname: unused\n---\n")
    entry(root, "bad", f"---\ndescription: [{secret}\n---\n")
    entry(root, "list", "---\n- test\n---\n")
    entry(root, "module", good)
    entry(root, "module", "throw Error('must never evaluate')", "flow.ts")
    entry(root, "skill", good, "SKILL.md")
    entry(root, "priority", "---\ndescription: Markdown wins\n---")
    entry(root, "priority", "---\ndescription: Skill loses\n---", "SKILL.md")
    entry(root, "system/internal", good)
    for skipped in (".hidden", "node_modules", "channels", "connections"):
        entry(root, skipped, good)
    entry(root, "a/channels", good)
    entry(root, "a", good)
    entry(root, "\U00010000", good)
    entry(root, "\ue000", good)
    deep = "/".join(["depth"] * 33)
    entry(root, deep, good)

    oversized = entry(root, "oversized", good)
    with oversized.open("r+b") as stream:
        stream.truncate(4 * 1024 * 1024 + 1)
    partial = "---\ndescription: look-alike\n"
    entry(root, "partial", partial + "\n" * (65536 - len(partial) - 3) + "---not-a-fence")
    entry(root, "exact", partial + "\n" * (65536 - len(partial) - 3) + "---")

    foreign = entry(project, "foreign", f"---\ndescription: {secret}\n---\n")
    (root / "foreign-directory").symlink_to(foreign.parent, target_is_directory=True)
    links = root / "foreign-file"
    links.mkdir()
    (links / "flow.mdx").symlink_to(foreign)
    pipe = root / "pipe"
    pipe.mkdir()
    os.mkfifo(pipe / "flow.mdx")

    actual = run(root)
    assert actual["_tag"] == "flows"
    items = actual["items"]
    expected = {
        "a/channels": "usable",
        "a": "usable",
        "a/inner": "雪",
        "exact": "look-alike",
        "long": "🚀" * 1024,
        "priority": "Markdown wins",
        "skill": "usable",
        "z-good": "folded line",
        "\U00010000": "usable",
        "\ue000": "usable",
    }
    assert sorted(actual.get("warnings", []), key=lambda w: (w["path"].encode("utf-16-be"), w["code"], w["message"])) == actual["warnings"]
    assert [(item["flowId"], item["description"]) for item in items] == list(expected.items()), actual
    for item in items:
        assert item["inputSchema"] == {
            "dialect": "draft-2020-12",
            "schema": {
                "type": "object", "properties": {"args": {"type": "string"}},
                "required": ["args"], "additionalProperties": True,
            },
            "definitions": {},
        }
    assert secret not in json.dumps(actual), actual
    warnings = {(item["code"], Path(item["path"]).relative_to(root).as_posix()) for item in actual["warnings"]}
    assert warnings == {
        ("root_level_entry", "flow.mdx"),
        ("name_field_ignored", "z-good/flow.mdx"),
        ("invalid_description", "long/flow.mdx"),
        ("name_field_ignored", "missing/flow.mdx"),
        ("missing_description", "missing/flow.mdx"),
        ("frontmatter_parse_error", "bad/flow.mdx"),
        ("missing_description", "bad/flow.mdx"),
        ("frontmatter_parse_error", "list/flow.mdx"),
        ("missing_description", "list/flow.mdx"),
        ("multiple_entry_files", "module"),
        ("unsupported_module", "module/flow.ts"),
        ("multiple_entry_files", "priority"),
        ("max_depth_exceeded", deep),
        ("entry_too_large", "oversized/flow.mdx"),
        ("missing_description", "partial/flow.mdx"),
    }, warnings
    run(project / "missing", 1, "DiscoveryError: root_missing")
    alias = project / "alias"
    alias.symlink_to(root, target_is_directory=True)
    run(alias, 1, "DiscoveryError: read_failed")
    run(str(alias) + "/", 1, "DiscoveryError: read_failed")
    empty = project / "empty"
    empty.mkdir()
    assert run(empty) == {"_tag": "flows", "items": []}
    assert list(root.glob(".flows")) == []

    # A root whose Markdown files all miss the entry names keeps its empty catalog and says why.
    stray = project / "stray"
    entry(stray, ".", good, "hello.md")
    entry(stray, "release", good, "flow.md")
    entry(stray, "release", good, "Flow-notes.mdx")
    (stray / "linked.md").symlink_to(stray / "hello.md")
    entry(stray, "node_modules", good, "skipped.md")
    entry(stray, "release", "not Markdown", "notes.txt")
    listing = [binary, "ls", "--flow-root", stray, "--json"]
    result = subprocess.run(listing, capture_output=True, timeout=12)
    assert result.returncode == 0 and json.loads(result.stdout) == {"_tag": "flows", "items": []}, result
    assert result.stderr.decode() == (
        "No flow entries found. Markdown files ignored: 3. "
        "Store each flow as NAME/flow.mdx or NAME/SKILL.md under the flow root.\n"
    ), result.stderr
    # An entry that was found but rejected, or a directory too deep to read, has its own warning.
    for path, contents, code in (("hello", "no frontmatter", None), ("/".join("d" * 33), good, "max_depth_exceeded")):
        warned = project / f"warned-{code}"
        entry(warned, ".", good, "notes.md")
        entry(warned, path, contents)
        listing = run(warned)
        assert listing["items"] == [] and listing["warnings"], listing
        assert code is None or listing["warnings"][0]["code"] == code, listing
    # Supporting Markdown beside a real entry is normal and stays quiet.
    entry(stray, "release", good, "SKILL.md")
    assert [item["flowId"] for item in run(stray)["items"]] == ["release"]

    readme = Path(__file__).resolve().parents[1] / "README.md"
    checkout = project / "checkout"
    (checkout / "dist").mkdir(parents=True)
    (checkout / "dist/smithers-blood").symlink_to(binary)
    result = subprocess.run(
        ["sh", "-eu", "-c", quick_start(readme.read_text(encoding="utf-8"))],
        cwd=checkout, capture_output=True, timeout=30, env={**os.environ, "TMPDIR": str(project)},
    )
    assert result.returncode == 0 and not result.stderr, result
    pages = [json.loads(line) for line in result.stdout.splitlines() if line.startswith(b"{")]
    assert [[item["flowId"] for item in page["items"]] for page in pages] == [["hello"], ["hello"]], pages
    assert not any("warnings" in page for page in pages), pages

print("Descriptor-backed local discovery passed metadata, order, limits, and confinement fixtures.")
