"""Verify integration wire records and their use by the normal retry entry point."""

import json
from pathlib import Path
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()
docs = "https://github.com/smithersai/smithers/blob/main/packages/errors/docs/reference/error-codes.md"
suffix = f" See {docs}"
permanent = "/integrations/IntegrationFailure"
transient = "/integrations/RetryableIntegrationFailure"


def invoke(args, value, code=0):
    result = subprocess.run([binary, *args], input=json.dumps(value).encode(), capture_output=True, timeout=10)
    assert result.returncode == code, result
    assert not (result.stdout if code else result.stderr), result
    return json.loads(result.stderr if code else result.stdout)


error = invoke(["integration", "error"], {"code": "INVALID_INPUT", "summary": f"service \t{suffix}{suffix}\ufeff"})
assert error == {"error": {"_tag": "SmithersError", "code": "INVALID_INPUT", "summary": "service \t", "docsUrl": docs},
                 "message": f"service \t{suffix}"}
assert invoke(["integration", "error"], {"code": "INTEGRATION_ERROR", "summary": "\u00a0", "details": {}})["message"] == "\u00a0"
assert invoke(["integration", "error"], {"code": "INTEGRATION_ERROR", "summary": "x", "details": []}, 1)["error"] == "invalid_error_details"
assert invoke(["integration", "error"], {"code": "__proto__", "summary": "x"}, 1)["error"] == "invalid_integration_request"

signal = invoke(["integration", "signal"], {"service": "\ufeffgithub\u3000", "event": "pull_request.opened"})
assert signal == {"name": "integration:github:pull_request.opened", "receivedBy": "integration:github"}
assert invoke(["integration", "parse-signal"], {"name": signal["name"]}) == {"service": "github", "event": "pull_request.opened"}
for invalid in ("Integration:github:opened", "integration:github:", "integration: github:opened", "integration:github:opened:extra"):
    assert invoke(["integration", "parse-signal"], {"name": invalid}) is None
bad = invoke(["integration", "signal"], {"service": "one:two", "event": "opened"}, 1)
assert bad["code"] == "INVALID_INPUT" and bad["details"] == {"service": "one:two"}

event = {"source": "github", "eventName": signal["name"], "correlationId": None, "dedupeKey": "delivery-123",
         "payload": {"number": 42}, "receivedAtMs": 1700000000000}
assert invoke(["integration", "event"], event) == {"name": signal["name"], "payload": {"number": 42}}
for bad in ({**event, "eventName": "integration:github:opened:extra"}, {**event, "source": ""}, {**event, "dedupeKey": ""},
            {key: value for key, value in event.items() if key != "payload"},
            {key: value for key, value in event.items() if key != "correlationId"}):
    assert invoke(["integration", "event"], bad, 1)["error"] == "invalid_external_event"

facts = {"reason": "delivery-failed", "summary": "no response", "details": {
    "outcomeUnknown": True, "retryAfterMillis": 61000, "deliveredMessageIds": [1, 9007199254740991], "extra": "discard"}}
stopped = invoke(["integration", "failure"], facts)
assert stopped == {"_tag": permanent, "reason": "delivery-failed", "message": "no response", "retryable": False,
                   "outcomeUnknown": True, "deliveredMessageIds": [1, 9007199254740991]}
retry = invoke(["integration", "failure"], {**facts, "reconciles": True})
assert retry == {**stopped, "_tag": transient, "retryable": True, "retryAfterMillis": 61000}
policy = {"initialMs": 500, "factor": 2, "maxMs": 60000, "maxAttempts": 3, "nonRetryable": [permanent]}
assert invoke(["retry", "decide"], {"policy": policy, "attempt": 1, "error": stopped}) == {"_tag": "GiveUp", "reason": "nonRetryable"}
assert invoke(["retry", "decide"], {"policy": policy, "attempt": 1, "error": retry}) == {"_tag": "RetryAfter", "delayMs": 60000}

for bad in (0, -1, 1.5, 9007199254740992, "1", None):
    invalid = invoke(["integration", "failure"], {**facts, "summary": "a" * 510 + "😀️!",
                     "details": {"retryable": True, "retryAfterMillis": "1", "deliveredMessageIds": [2, bad]}})
    assert invalid == {"_tag": transient, "reason": "delivery-failed", "retryable": True, "message": "a" * 510 + "…"}
assert invoke(["integration", "failure"], {**facts, "reconciles": True, "details": {"retryable": True, "retryAfterMillis": 0}})["retryAfterMillis"] == 0

print("Integration CLI preserved documented errors, canonical event routing, and durable retry dispositions.")
