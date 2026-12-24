"""Exercise durable retry decisions through the CLI using an independent backoff oracle."""

import json
import math
from pathlib import Path
from random import Random
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()
seed = 70783
standard = {"initialMs": 20, "factor": 2, "maxMs": 500}


def decide(policy, attempt, *, live=False, **options):
    args = ("--jitter",) if live else ()
    request = json.dumps({"policy": policy, "attempt": attempt, **options}).encode()
    command = subprocess.run([binary, "retry", "decide", *args], input=request, capture_output=True, timeout=20)
    assert command.returncode == 0 and not command.stderr, command
    return json.loads(command.stdout)


def give_up(reason):
    return {"_tag": "GiveUp", "reason": reason}


def after(delay):
    return {"_tag": "RetryAfter", "delayMs": delay}


limited = {**standard, "expirationMs": 50, "maxAttempts": 4}
assert decide(limited, 3, elapsedMs=29, error={"retryAfterMillis": 4000}) == after(21)
assert decide(limited, 3, elapsedMs=30) == after(20)
assert decide(limited, 3, elapsedMs=31) == give_up("expired")
assert decide(limited, 4, elapsedMs=100) == give_up("exhausted")
assert decide(limited, 2, elapsedMs=-1) == give_up("exhausted")
assert decide({**standard, "factor": 0.5, "expirationMs": 50}, 3, elapsedMs=45) == after(5)
assert decide({**standard, "factor": 0.5, "expirationMs": 50}, 3, elapsedMs=46) == give_up("expired")
assert decide({**standard, "initialMs": 0}, 1) == give_up("exhausted")
assert decide(standard, 9007199254740992) == give_up("exhausted")
assert decide(standard, 9007199254740991) == after(500)
assert decide({**standard, "factor": 0.5}, 9007199254740991) == give_up("exhausted")
assert decide(standard, 2, error={"retryAfterMillis": 0}) == after(40)
assert decide(standard, 2, error={"retryAfterMillis": "200"}) == after(40)
assert decide({**standard, "jitterRatio": 1}, 2, random=0) == after(0)
assert decide({**standard, "jitterRatio": 1}, 2, random=1.01) == give_up("exhausted")
assert decide({**standard, "jitterRatio": 0.000002}, 1, random=1)["delayMs"] <= 20

allow = {**limited, "retryable": [{"tag": "Provider", "code": "busy"}]}
assert decide(allow, 1, error={"_tag": "Provider", "code": "busy"}) == after(20)
assert decide(allow, 1, error={"_tag": "Provider", "code": "unknown"}) == give_up("nonRetryable")
assert decide(allow, 1, error={"name": "Provider", "code": "busy"}) == after(20)
assert decide({**allow, "nonRetryable": ["Provider"]}, 1, error={"_tag": "Provider", "code": "busy"}) == give_up("nonRetryable")
for tag in ("CacheCorruptionDetected", "AttemptEvidenceQuarantined"):
    tag = "@smthrs/engine-store/" + tag
    assert decide({**standard, "retryable": [{"tag": tag}]}, 1, error={"_tag": tag}) == give_up("nonRetryable")

for _ in range(10):
    result = decide({**standard, "jitterRatio": 0.5}, 1, live=True)
    assert result["_tag"] == "RetryAfter" and 10 <= result["delayMs"] <= 20

rng = Random(seed)
for index in range(96):
    initial = rng.randint(1, 150)
    factor = rng.choice([0.5, 1, 2, 4])
    maximum = initial + rng.randint(0, 5000)
    attempt = rng.randint(1, 10)
    budget = rng.randint(1, 5000)
    elapsed = rng.randint(0, 6000)
    left = budget - elapsed
    sample = rng.choice([0, 0.25, 0.5, 0.75, 1])
    ratio = rng.choice([0, 0.25, 0.5, 0.75, 1])
    hint = rng.randint(0, 6000)
    raw = initial * math.prod([factor] * (attempt - 1))
    if left < min(raw, initial):
        expected = give_up("expired")
    else:
        edge = min(left, maximum)
        wait = min(edge, raw) * (1 - ratio * (1 - sample))
        expected = after(min(edge, max(hint, wait)))
    result = decide({"initialMs": initial, "factor": factor, "maxMs": maximum, "expirationMs": budget,
                     "jitterRatio": ratio}, attempt, elapsedMs=elapsed, random=sample, error={"retryAfterMillis": hint})
    assert result == expected, (seed, index, result, expected)

print(f"Retry decisions passed typed refusal, live jitter and 96 generated policies (seed {seed}).")
