"""Check preparation against the same measured source and approved descriptor."""
import json
import pathlib
import subprocess
import sys
import tempfile

binary = pathlib.Path(sys.argv[1]).resolve()


def call(operation, request, code=0):
    run = subprocess.run([binary, "registry", operation], input=json.dumps(request),
                         capture_output=True, text=True, timeout=10, check=False)
    assert run.returncode == code, (run.returncode, run.stdout, run.stderr)
    return json.loads(run.stdout if code == 0 else run.stderr)


def approve(entry):
    return call("identify-markdown", entry)["identity"]


with tempfile.TemporaryDirectory() as temp:
    home = pathlib.Path(temp)
    left = home / "left"
    right = home / "right"
    content = ("---\ndescription: Report\nmodel: [default, fallback]\nflows: [read, grep]\n"
               "capabilities: [read, grep]\nsandbox: {provider: container, network: none}\n"
               "budget: {tokens: 100, onExceeded: park}\ndeadline: 10 seconds\n"
               "disable-model-invocation: true\n---\nRead the report.\n")
    entries = []
    for root in [left, right]:
        path = root / "report" / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(content)
        entries.append({"path": str(path), "provenance": {"root": str(root), "source": "project"}})
    first, second = map(approve, entries)
    assert first["executionDigest"] == second["executionDigest"]
    assert first["declarationDigest"] != second["declarationDigest"]
    request = {"entry": entries[1], "approvedExecutionDigest": first["executionDigest"], "args": "today",
               "availableDelegates": ["reader", "agent"]}
    binding = call("bind-markdown", request)
    assert binding["identity"] == second and binding["delegate"] == "agent"
    payload = binding["invocation"]
    assert payload["input"] == {"args": "today"} and payload["model"] == ["default", "fallback"]
    assert payload["prompt"].startswith("Read the report.\n") and str(right) in payload["prompt"]
    assert payload["placement"] == "sandbox" and payload["placementOptions"] is None
    assert payload["flows"] == ["read", "grep"] and payload["capabilities"] == ["read", "grep"]
    assert binding["sandbox"]["network"] == "none" and binding["budget"]["deadline"] == 10000
    assert call("bind-markdown", {**request, "fromModel": True}, 1)["code"] == "model_invocation_disabled"
    assert call("bind-markdown", {**request, "availableDelegates": ["reader"]}, 1)["code"] == "missing_delegate"
    assert call("bind-markdown", {**request, "approvedExecutionDigest": ""}, 1)["code"] == "invalid_approval"
    assert call("bind-markdown", {**request, "entry": {**entries[1], "name": "replacement"}}, 1)["code"] == "execution_changed"

    path = pathlib.Path(entries[1]["path"])
    path.write_text(content + "Changed without approval.\n")
    assert call("bind-markdown", request, 1)["code"] == "execution_changed"
    path.write_text("---\ndescription: Ambiguous\nflows: [a, b]\n---\nBody")
    request["approvedExecutionDigest"] = approve(entries[1])["executionDigest"]
    assert call("bind-markdown", request, 1)["code"] == "ambiguous_delegate"
    path.write_text("---\ndescription: One delegate\nflows: [reader]\n---\nBody")
    request["approvedExecutionDigest"] = approve(entries[1])["executionDigest"]
    assert call("bind-markdown", request)["delegate"] == "reader"

print("Markdown binding checks approved identity, workspace relocation, and delegate and limit propagation.")
