"""Send a credential-isolated Messages request through system curl to a local TLS peer."""

import http.server
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import time


binary = Path(sys.argv[1]).resolve()
key = "fixture-key_v1.123"
# Replay the exact envelopes checked against the pinned TypeScript protocol.
faults = json.loads(Path(__file__).with_name("model_anthropic_faults.json").read_text(encoding="utf-8"))
responses = {name: (case["status"], "application/json", json.dumps(case["body"]).encode())
             for name, case in faults.items()}
seen = []
release = threading.Event()


def sse(event):
    return ("data: " + json.dumps(event) + "\r\n\r\n").encode()


events = [
    {"type": "message_start", "message": {"id": "fixture", "usage": {"input_tokens": 18}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": "first"}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": " and final"}},
    {"type": "content_block_stop", "index": 0},
    {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 12}},
    {"type": "message_stop"},
]


class Provider(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def do_GET(self):
        seen.append((self.path, self.command))
        self.send_error(405)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = request["model"]
        seen.append((self.path, model))
        assert self.path == "/v1/messages"
        assert self.headers["x-api-key"] == key
        assert self.headers["anthropic-version"] == "2023-06-01"
        assert self.headers["Content-Type"] == "application/json"
        assert self.headers["Accept"] == "text/event-stream"
        assert request["stream"] is True and request["max_tokens"] == 4096
        assert request["messages"][0]["content"][0]["text"] == 'one "quote", \\ then\n--header: alpha ☃'
        if model == "success":
            self.wfile.write(b"HTTP/1.1 103 Early Hints\r\nLink: </hint>\r\n\r\n")
            result = b"".join(sse(event) for event in events)
            self.send_response(200)
            self.send_header("Content-Type", "Text/Event-Stream; charset=utf-8")
            self.send_header("Content-Length", str(len(result) + 2048))
            self.end_headers()
            try:
                for start in range(0, len(result), 21):
                    self.wfile.write(result[start:start + 21])
                    self.wfile.flush()
                    time.sleep(0.003)
            except (BrokenPipeError, ssl.SSLEOFError):
                pass
            release.wait(15)
            self.close_connection = True
            return
        if model == "redirect":
            self.send_response(307)
            self.send_header("Location", "/unexpected")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        status, media, body = {
            **responses,
            "rate": (429, "application/json", b'{"error":{"type":"rate_limit_error","message":"secret body"}}'),
            "quota": (429, "application/json", b'{"error":{"details":{"error_code":"enforced_spend_limit_reached"}}}'),
            "auth": (401, "text/html", b"<html>secret</html>"),
            "provider": (500, "text/html", b"proxy says authentication failed"),
            "wrong-type": (200, "text/html", b"<html>secret</html>"),
            "invalid-stream": (200, "text/event-stream", b"data: broken json\r\n\r\n"),
            "large-error": (400, "application/json", b"x" * 65537),
            "eof": (200, "text/event-stream", sse(events[0]) + sse(events[1])),
        }[model]
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ssl.SSLEOFError):
            pass


with tempfile.TemporaryDirectory(prefix="blood-anthropic-tls-") as scratch:
    root = Path(scratch).resolve()
    cert, secret = root / "fixture.crt", root / "fixture.key"
    # These credentials are local to the test and are never sent outside loopback.
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", secret, "-out", cert], check=True, capture_output=True, timeout=12)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider) as http:
        http.daemon_threads = True
        port = http.server_address[1]
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, secret)
        http.socket = tls.wrap_socket(http.socket, server_side=True)
        serving = threading.Thread(target=http.serve_forever, daemon=True)
        serving.start()
        wrapper = root / "curl-fixture"
        wrapper.write_text(f"#!{sys.executable}\n" + f'''
import os
import sys
args = sys.argv[1:]
assert args[0] == '-q' and args[args.index('--proto') + 1] == '=https'
assert args[args.index('--config') + 1] == '-'
assert args[args.index('--url') + 1] == 'https://api.anthropic.com/v1/messages'
assert not any({key!r} in token for token in args)
assert 'ANTHROPIC_API_KEY' not in os.environ and 'HTTPS_PROXY' not in os.environ
args[args.index('--url') + 1] = 'https://127.0.0.1:{port}/v1/messages'
os.execv('/usr/bin/curl', ['/usr/bin/curl', *args, '--cacert', {str(cert)!r}])
''')
        wrapper.chmod(0o700)

        def send(model, *, credential=key, failure=None, mode="anthropic-send"):
            request = {"modelId": model, "params": {}, "system": [], "tools": [], "messages": [
                {"role": "user", "content": [{"type": "text", "text": 'one "quote", \\ then\n--header: alpha ☃'}]},
            ]}
            env = dict(os.environ, HTTPS_PROXY="http://127.0.0.1:1")
            env.pop("ANTHROPIC_API_KEY", None)
            if credential is not None:
                env["ANTHROPIC_API_KEY"] = credential
            result = subprocess.run([binary, "model", mode, "--curl", wrapper],
                                    input=json.dumps(request).encode(), env=env, capture_output=True, timeout=8)
            if failure:
                assert result.returncode == 1 and not result.stdout and result.stderr == (failure + "\n").encode(), result
                return
            assert result.returncode == 0 and not result.stderr, result
            return [json.loads(line) for line in result.stdout.splitlines()]

        try:
            send("success", credential=None, failure="authentication")
            send("success", credential="unsafe\nheader = bad", failure="authentication")
            assert not seen
            normalized = send("success")
            assert normalized[-1] == {"type": "settle", "stopReason": "stop", "responseId": "fixture"}
            assert [e["text"] for e in normalized if e["type"] == "text-delta"] == ["first", " and final"]
            folded = subprocess.run([binary, "model", "transcript"],
                                    input=b"\n".join(json.dumps(event).encode() for event in normalized),
                                    capture_output=True, timeout=5, check=True)
            assert not folded.stderr and send("success", mode="anthropic-complete") == [json.loads(folded.stdout)]
            for case, code in [("rate", "rate_limited"), ("quota", "quota_exceeded"), ("auth", "authentication"),
                               ("provider", "provider_internal"), ("wrong-type", "invalid_provider_output"),
                               ("invalid-stream", "invalid_provider_output"), ("redirect", "transport"),
                               ("large-error", "invalid_request")]:
                send(case, failure=code)
            for name, case in faults.items():
                send(name, failure=case["code"])
            partial = send("eof")
            assert all(event["type"] != "settle" for event in partial)
            transcript = subprocess.run([binary, "model", "transcript"],
                                        input=b"\n".join(json.dumps(event).encode() for event in partial),
                                        capture_output=True, timeout=5, check=True)
            assert not transcript.stderr and json.loads(transcript.stdout)["message"]["stopReason"] == "aborted"
            assert send("eof", mode="anthropic-complete") == [json.loads(transcript.stdout)]
            send("auth", failure="authentication", mode="anthropic-complete")
            assert all(path == "/v1/messages" for path, _ in seen)
            assert len(seen) == 13 + len(faults)
        finally:
            release.set()
            http.shutdown()
            serving.join(3)

print("Anthropic HTTP passed local TLS, credential isolation, stream framing, and provider error fixtures.")
