"""Exercise the public descriptor, body digest, and limits boundaries."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

binary = pathlib.Path(sys.argv[1]).resolve()


def call(command, payload, expected=0):
    run = subprocess.run([binary, "registry", command], input=json.dumps(payload), text=True,
                         capture_output=True, timeout=10, check=False)
    assert run.returncode == expected, (run.returncode, run.stderr, run.stdout)
    return json.loads(run.stdout if expected == 0 else run.stderr)


with tempfile.TemporaryDirectory() as temp:
    root = pathlib.Path(temp)
    directory = root / "report"
    directory.mkdir()
    skill = directory / "SKILL.md"
    request = {"path": str(skill), "provenance": {"source": "project", "root": str(root)}}
    text = ("---\nname: report\ndescription: Summarize\nmodel: [primary, fallback]\n"
            "flows: [read, grep]\ncapabilities: [read, read, grep]\n"
            "effects: {reads: [reports], tier: sealed}\n"
            "sandbox: {provider: container, network: none, cpus: 0.5, memoryMib: 128}\n"
            "budget: {tokens: 2048, usd: 0.01, onExceeded: park}\ndeadline: 1.25 seconds\n"
            "disable-model-invocation: true\n---\nRead the report.\n")
    skill.write_text(text)
    result = call("describe-markdown", request)
    assert [warning["code"] for warning in result["warnings"]] == ["name_field_ignored"]
    desc = result["descriptor"]
    assert desc["path"] == str(skill) and desc["name"] == "report"
    assert desc["body"]["contentDigest"] == hashlib.sha256(text.encode()).hexdigest()
    assert desc["input"] == {"_tag": "MarkdownArgs"} and desc["output"] == {"_tag": "MarkdownOutput"}
    assert desc["placement"]["value"] == "sandbox"
    assert desc["sandbox"] == {"provider": "container", "network": "none", "cpus": .5, "memoryMib": 128}
    assert desc["budget"] == {"tokens": 2048, "usd": .01, "onExceeded": "park", "deadline": 1250}
    assert desc["model"]["value"] == ["primary", "fallback"]
    assert not desc["modelInvocable"]
    assert desc["capabilities"] == ["read", "grep"] and desc["effects"]["tier"] == "sealed"
    assert call("run-prompt", {"body": desc["body"], "args": "today"}).startswith("Read the report.\n")

    skill.write_text("---\ndescription: Updated\n---\nNew instructions.\n")
    assert call("load-markdown", desc["body"], 1) == "execution_changed"
    assert call("describe-markdown", request)["descriptor"]["capabilities"] == []
    trusted = {**request, "undeclaredCapabilities": "all"}
    assert call("describe-markdown", trusted)["descriptor"]["capabilities"] == ["*"]
    pack = {"name": "pack", "version": "1.0", "origin": "installed"}
    foreign = {**trusted, "provenance": {**request["provenance"], "pack": pack}}
    desc = call("describe-markdown", foreign)["descriptor"]
    assert desc["capabilities"] == [] and desc["provenance"]["pack"] == pack
    skill.write_text("---\ndescription: Denial\ncapabilities: []\n---\nBody")
    assert call("describe-markdown", trusted)["descriptor"]["capabilities"] == []

    for fields, code in [("budget: {toknes: 400}", "invalid_budget"),
                         ("deadline: 0.1 millis", "invalid_deadline"),
                         ("sandbox: {provider: container, timeoutSecs: 0}", "invalid_sandbox"),
                         ("placement: local\nsandbox: {provider: container}", "invalid_sandbox"),
                         ("model: ['']", "invalid_model"),
                         ("capabilities: {read: true}", "invalid_capabilities")]:
        skill.write_text(f"---\ndescription: Refuse\n{fields}\n---\nBody")
        result = call("describe-markdown", request)
        assert result["descriptor"] is None and code in [warning["code"] for warning in result["warnings"]], result

    link = directory / "other.md"
    os.symlink(skill, link)
    assert call("describe-markdown", {**request, "path": str(link)}, 1) == "body_unavailable"

print("Markdown descriptor binds measured source, source authority, typed options, and resource ceilings.")
