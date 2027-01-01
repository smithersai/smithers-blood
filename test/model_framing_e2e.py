"""Exercise bounded provider framing through the installed streaming CLI."""

import json
from pathlib import Path
import random
import re
import select
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()
seed = 80513
rng = random.Random(seed)


def call(format, wire, *flags, frames=(), error=None):
    args = [binary, "model", "frames", format, *flags]
    result = subprocess.run(args, input=wire, capture_output=True, timeout=15)
    assert result.returncode == (int(error is not None)), result
    assert result.stderr == (error.encode() + b"\n" if error else b""), result
    assert [json.loads(line) for line in result.stdout.splitlines()] == list(frames), result


sse = (b"\xef\xbb\xbf\xef\xbb\xbf: ping\r\n"
       b"event: ignored\nid: ignored\nretry: 82\ndata: one\rdata: two\r\n\r\n"
       b"data\ndata:\n\ndata: [DONE]\n\ndata: leftover\n\n")
ndjson = b"\xef\xbb\xbf  {}\r\n\xe2\x80\xa8 \xc2\xa0\n\xc2\x85\rfalse\n\xf0\x9f\x9a"
for chunk in [1, 2, 5, 11, 64]:
    flags = ["--chunk-bytes", str(chunk)]
    call("sse", sse, "--require-frame", *flags, frames=["one\ntwo", "\n"])
    call("ndjson", ndjson, *flags, frames=["  {}", "\u0085", "false", "\ufffd"])
    call("sse", b"data: incomplete\r\n", *flags)
    call("sse", b"data: incomplete\r\n", "--require-frame", *flags, error="invalid_provider_output")

call("sse", b"data: [DONE]\n\n", "--require-frame")
call("sse", b"data:\n\n", "--require-frame", error="invalid_provider_output")
call("sse", b":x\r\ndata: 42\r\n\r\n", "--record-bytes", "12", "--response-bytes", "17", frames=["42"])
call("sse", b":x\r\ndata: 42\r\n\r\n", "--record-bytes", "11", error="invalid_provider_output")
call("ndjson", b"{}\r\n[]", "--record-bytes", "2", "--response-bytes", "6", frames=["{}", "[]"])
call("ndjson", b"{}\r\n[]", "--record-bytes", "2", "--response-bytes", "5", error="invalid_provider_output")
call("ndjson", b"{}\n123", "--record-bytes", "2", "--chunk-bytes", "16", error="invalid_provider_output")
call("ndjson", b"{}\n123", "--record-bytes", "2", "--chunk-bytes", "3", frames=["{}"], error="invalid_provider_output")
call("sse", b"", "--record-bytes", "0", error="invalid_request")
call("sse", b"", "--response-bytes", "9007199254740992", error="invalid_request")
call("ndjson", b"", "--chunk-bytes", "65537", error="invalid_request")
call("wrong", b"", error="invalid_request")

for _ in range(20):
    # Python's replacement decoder is an independent oracle for malformed UTF-8.
    body = bytes(rng.choice([byte for byte in range(256) if byte not in (10, 13)]) for _ in range(rng.randrange(1, 64)))
    call("ndjson", b"L" + body, "--chunk-bytes", str(rng.randrange(1, 12)),
         frames=[(b"L" + body).decode("utf-8", "replace")])


def sse_oracle(raw):
    """Decode a whole response with Python, independent of the byte-stream implementation."""
    # The text decoder and the SSE parser each strip one leading mark.
    text = raw.decode("utf-8-sig", errors="replace").removeprefix("\ufeff")
    frames, event = [], []
    # The last element is unterminated, even when it is the empty suffix at EOF.
    for line in re.split(r"\r\n?|\n", text)[:-1]:
        if line:
            name, _, value = line.partition(":")
            if name == "data":
                event.append(value.removeprefix(" "))
            continue
        payload = "\n".join(event)
        event.clear()
        if payload == "[DONE]":
            break
        if payload:
            frames.append(payload)
    return frames


# Exercise every byte cut before a final delimiter, including inside the BOM,
# the astral scalar, and the CRLF preceding the final blank line.
complete = "\ufeffdata: 🚀\r\ndata:  雪\r\n\r\n".encode()
for end in range(len(complete) + 1):
    prefix = complete[:end]
    expected = sse_oracle(prefix)
    call("sse", prefix, "--require-frame", "--chunk-bytes", "1", frames=expected,
         error=None if expected else "invalid_provider_output")

# Assemble mixed complete and incomplete events. Avoid shaping the reference
# parser around any assumed chunk size. Oversized reads still go through stdin.
terms = [b"\r", b"\n", b"\r\n"]
parts = [b"data", b"data:", b": ping", b"event: data", b"id: ignored",
         b"data:  keep spaces ", b"data:\tvalue", b"data: [DONE] ", b"Data: skip",
         b"data: \xed\xa0\x80", b"data: \xf0\x9f", b"data:\x00", "data: 雪🚀".encode(),
         b"\xef\xbb\xbfdata: later", b"", b""]
for case in range(16):
    raw = b"\xef\xbb\xbf" * (case % 3)
    raw += b"".join(rng.choice(parts) + rng.choice(terms) for _ in range(48))
    raw += b"\n\ndata: [DONE]\n\ndata: late\n\n" if case % 2 else b"data: partial"
    call("sse", raw, "--chunk-bytes", str(rng.randrange(1, 65)), frames=sse_oracle(raw))

# A response can contain many lines but one logical event. Limits count raw
# octets with CRLF folded only for record accounting, including ignored fields.
large = b": keepalive\r\ndata: " + b"x" * 65518 + "🌱".encode() + b"\r\ndata: z\r\n\r\n"
record_bytes = len(large.replace(b"\r\n", b"\n")) - 1
call("sse", large, "--chunk-bytes", "65536", "--record-bytes", str(record_bytes),
     "--response-bytes", str(len(large)), frames=sse_oracle(large))
call("sse", large, "--record-bytes", str(record_bytes - 1), error="invalid_provider_output")
# End on LF so the frame cannot dispatch before its last response byte.
lf_only = large.replace(b"\r\n", b"\n")
call("sse", lf_only, "--response-bytes", str(len(lf_only) - 1), error="invalid_provider_output")

# A frame is available before the transport closes, and [DONE] ends pulling without an EOF.
proc = subprocess.Popen([binary, "model", "frames", "sse", "--require-frame"], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    proc.stdin.write(b"data: live\r\n\r\n")
    proc.stdin.flush()
    readable, _, _ = select.select([proc.stdout], [], [], 10)
    assert readable and json.loads(proc.stdout.readline()) == "live"
    proc.stdin.write(b"data: [DONE]\n\n")
    proc.stdin.flush()
    assert proc.wait(10) == 0
    assert proc.stdout.read() == b"" and proc.stderr.read() == b""
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait(5)
    proc.stdin.close()
    proc.stdout.close()
    proc.stderr.close()

print(f"Provider framing preserved live delivery, typed budget refusal, and malformed UTF-8 with seed {seed}.")
