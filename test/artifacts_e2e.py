"""Exercise the installed binary's content-addressed artifact store."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random
import resource
import signal
import stat
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 80431
rng = random.Random(seed)
maximum = 16 * 1024 * 1024


def run(workspace, verb, digest=None, body=None, preexec=None):
    argv = [binary, "artifacts", verb, "--workspace", workspace]
    if digest is not None:
        argv.append(digest)
    return subprocess.run(argv, input=body, timeout=20, capture_output=True, preexec_fn=preexec)


def success(result, raw=False):
    assert result.returncode == 0 and not result.stderr, result
    return result.stdout if raw else json.loads(result.stdout)


def refused(result, reason):
    assert result.returncode == 1 and result.stdout == b"" and result.stderr == reason.encode() + b"\n", result


def digest_of(data):
    return hashlib.sha256(data).hexdigest()


with tempfile.TemporaryDirectory(prefix="blood-artifact-") as directory:
    root = Path(directory).resolve()
    workspace = root / "work"
    workspace.mkdir()
    objects = workspace / ".flows" / "objects"
    absent = "0" * 64
    assert success(run(workspace, "has", absent)) is False
    refused(run(workspace, "get", absent), "artifact_missing")
    assert success(run(workspace, "find-missing", body=json.dumps([absent, absent]).encode())) == [absent]
    assert not (workspace / ".flows").exists()
    for address in ["../cannot", "x" * 64, "F" * 64, "a" * 63, "a" * 65, "雪" * 64]:
        refused(run(workspace, "has", address), "invalid_digest")
    refused(run(workspace, "find-missing", body=b"{\"digest\":null}"), "invalid_input")
    refused(run(workspace, "find-missing", body=json.dumps([absent, "../invalid"]).encode()), "invalid_digest")
    refused(run(workspace, "find-missing", body=json.dumps([absent] * 4097).encode()), "resource_limit")
    assert not (workspace / ".flows").exists()

    data = [b"", b"\x00\xff\xfehello\r\n", bytes(range(256)), rng.randbytes(1024 * 1024)]
    data.extend(rng.randbytes(rng.randrange(12_000)) for _ in range(18))
    for payload in data:
        address = digest_of(payload)
        assert success(run(workspace, "put", body=payload)) == address
        stored = objects / address[:2] / address
        assert stored.read_bytes() == payload
        assert stat.S_IMODE(stored.stat().st_mode) == 0o600
        assert stat.S_IMODE(stored.parent.stat().st_mode) == 0o700
        assert success(run(workspace, "has", address)) is True
        assert success(run(workspace, "get", address), raw=True) == payload
        assert success(run(workspace, "put", body=payload)) == address
    first = digest_of(data[0])
    second = digest_of(data[1])
    missing = [absent, "f" * 64]
    assert success(run(workspace, "find-missing", body=json.dumps([
        first, missing[0], second, missing[1], missing[0], first,
    ]).encode())) == missing

    payload = b"publication\0will\nrepair"
    address = digest_of(payload)
    target = objects / address[:2] / address
    assert success(run(workspace, "put", body=payload)) == address
    target.write_bytes(b"corrupt")
    assert success(run(workspace, "has", address)) is True
    refused(run(workspace, "get", address), "artifact_corruption")
    assert success(run(workspace, "put", body=payload)) == address
    assert target.read_bytes() == payload

    crowded = rng.randbytes(64_000)
    crowded_address = digest_of(crowded)
    with ThreadPoolExecutor(max_workers=6) as pool:
        replies = list(pool.map(lambda _: run(workspace, "put", body=crowded), range(12)))
    assert [success(reply) for reply in replies] == [crowded_address] * 12
    assert success(run(workspace, "get", crowded_address), raw=True) == crowded

    locks = objects / ".locks"
    foreign = locks / f"{address}.lock"
    foreign.write_text("foreign-lease")
    refused(run(workspace, "put", body=payload), "unavailable")
    assert foreign.read_text() == "foreign-lease"
    assert list(locks.iterdir()) == [foreign]
    assert target.read_bytes() == payload
    foreign.unlink()

    def disk_limit():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (1024, 1024))

    denied = rng.randbytes(4096)
    failed_address = digest_of(denied)
    refused(run(workspace, "put", body=denied, preexec=disk_limit), "unavailable")
    assert success(run(workspace, "has", failed_address)) is False
    assert not list(objects.glob("*/*.tmp-*"))
    assert not list(locks.iterdir())

    over = b"x" * (maximum + 1)
    refused(run(workspace, "put", body=over), "resource_limit")
    oversized = objects / failed_address[:2] / failed_address
    with oversized.open("wb") as stream:
        stream.truncate(len(over))
    refused(run(workspace, "get", failed_address), "resource_limit")
    assert success(run(workspace, "put", body=denied)) == failed_address
    assert oversized.read_bytes() == denied

    # A linked workspace ancestor or a planted blob entry must never direct a write outside the store.
    outside = root / "outside"
    outside.mkdir()
    secret = outside / "blob"
    secret.write_bytes(b"separate workspace")
    target.unlink()
    target.symlink_to(secret)
    for verb in ["get", "has"]:
        refused(run(workspace, verb, address), "unavailable")
    refused(run(workspace, "put", body=payload), "unavailable")
    assert target.is_symlink() and secret.read_bytes() == b"separate workspace"
    target.unlink()
    os.mkfifo(target)
    refused(run(workspace, "get", address), "unavailable")
    refused(run(workspace, "has", address), "unavailable")
    target.unlink()
    rogue = root / "symlink"
    rogue.symlink_to(outside, target_is_directory=True)
    refused(run(rogue, "put", body=payload), "invalid_configuration")
    refused(run(rogue / "subdir", "has", address), "invalid_configuration")
    impostor = root / "impostor"
    impostor.mkdir()
    (impostor / ".flows").symlink_to(outside, target_is_directory=True)
    refused(run(impostor, "put", body=payload), "unavailable")
    assert list(outside.iterdir()) == [secret]

print(f"Artifact bytes matched SHA-256 with seed {seed}; concurrent publication, I/O refusal, and workspace confinement passed.")
