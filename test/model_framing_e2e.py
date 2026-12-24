"""Exercise bounded provider framing through the installed streaming CLI."""

import json
from pathlib import Path
import random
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
