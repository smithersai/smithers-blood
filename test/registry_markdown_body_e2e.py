"""Measure a Markdown body, verify its complete source, and render the compatible prompt."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
resources = "Supporting skill resources are available relative to this skill directory but are not loaded into context unless needed:"


def run(args, body=None, *, error=None):
    result = subprocess.run([binary, "registry", *args], input=None if body is None else json.dumps(body).encode(),
                            capture_output=True, timeout=10)
    if error:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-markdown-body-") as temporary:
    base = Path(temporary).resolve() / "fixture with spaces"
    base.mkdir()
    source = base / "flow.mdx"
    prompt_body = "\r\n# Prompt 雪\nUse the provided facts.\r\n"
    raw = ("\ufeff---\r\ndescription: fixture\r\n---  \t\r\n" + prompt_body).encode()
    source.write_bytes(raw)
    reference = run(["measure-markdown", str(source)])
    assert reference == {"_tag": "Markdown", "path": str(source), "baseDirectory": str(base), "contentDigest": sha256(raw).hexdigest()}
    assert run(["load-markdown"], reference) == {"_tag": "Prompt", "text": prompt_body, "baseDirectory": str(base)}
    expected = "\n".join([prompt_body, "", resources, "<skill_resources>", f"- Base directory: {base}",
                          "- Resolve relative resource paths from this directory and read only the files you need.", "</skill_resources>"])
    assert run(["run-prompt"], {"body": reference, "args": ""}) == expected
    assert run(["run-prompt"], {"body": reference, "args": "input\n 雪 "}) == expected + "\n\ninput\n 雪 "

    run(["load-markdown"], {**reference, "baseDirectory": str(base.parent)}, error="invalid_input")
    run(["load-markdown"], {key: value for key, value in reference.items() if key != "contentDigest"}, error="unmeasured")
    source.write_bytes(raw + b"only the last byte changed")
    run(["load-markdown"], reference, error="execution_changed")
    new_ref = run(["measure-markdown", str(source)])
    assert new_ref["contentDigest"] != reference["contentDigest"]
    assert run(["load-markdown"], new_ref)["text"] == prompt_body + "only the last byte changed"

    source.write_bytes(b"\xef\xbb\xbf# title \xff\n")
    ref = run(["measure-markdown", str(source)])
    assert run(["load-markdown"], ref)["text"] == "# title �\n"
    source.write_bytes(b"---\ndescription: no closing fence\n  ---\n")
    assert run(["load-markdown"], run(["measure-markdown", str(source)]))["text"] == source.read_text()

    alias = base / "alias.mdx"
    alias.symlink_to(source)
    run(["measure-markdown", str(alias)], error="body_unavailable")
    fifo = base / "fixture-fifo"
    os.mkfifo(fifo)
    run(["measure-markdown", str(fifo)], error="body_unavailable")
    with source.open("wb") as output:
        output.truncate(4 * 1024 * 1024 + 1)
    run(["measure-markdown", str(source)], error="resource_limit")

print("Verified complete Markdown source digests, stale reference rejection, and exact prompt rendering.")
