"""Exercise the http.Client profiles with metadata from a pinned OpenCode checkout.

Pass smithers-ci, packages/ai-blood and the directory populated by blood pkg fetch.
The optional --catalog directory adds the committed OpenCode #78044 fixture.
The tests create their own Git history without a provider, credentials or network.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


MANIFEST = "0c81909526bfa9bec1c3336444d1f98179d0367de27922a56c4ee2e024aa77b0"
CODEC_MANIFEST = "a49ce22aa7f176789081e159c94609a01c602a3f39be2fd26ad88f80e773277f"
LOCK = "ab253e69ea55ec036bb5900c016f012894f4764ba5114604784887af91ec0f95"


def pinned(path, *expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() not in expected:
        raise ValueError("Expected pinned metadata from OpenCode #78032, #78038 or #78044")
    return data


def exercise(binary, package, cache, root, catalog, profiles=None):
    manifest = pinned(package / "package.blood", MANIFEST, CODEC_MANIFEST)
    # The reviewed manifests differ only in the opening documentation line.
    # Test both profiles regardless of which checkout supplied the metadata.
    manifest = manifest.replace(b"AI package", b"AI SDK", 1)
    codec = manifest.replace(b"AI SDK", b"AI package", 1)
    assert hashlib.sha256(manifest).hexdigest() == MANIFEST
    assert hashlib.sha256(codec).hexdigest() == CODEC_MANIFEST
    lock = pinned(package / "package.lock", LOCK)
    repo = root / "project"
    ai = repo / "packages/ai-blood"
    src = ai / "src"
    src.mkdir(parents=True)
    scratch = root / "tmp"
    scratch.mkdir()
    env = dict(HOME=str(root), TMPDIR=str(scratch), PATH=os.environ["PATH"],
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="AI fixture", GIT_COMMITTER_NAME="AI fixture",
               GIT_AUTHOR_EMAIL="fixture@example.invalid", GIT_COMMITTER_EMAIL="fixture@example.invalid",
               BLOOD_PKG_CACHE=str(cache), BLOOD_OFFLINE="1")

    def git(*args):
        out = subprocess.check_output(["/usr/bin/git", "-c", "core.hooksPath=/dev/null",
                                       "-c", "commit.gpgSign=false", *args], cwd=repo, env=env, timeout=20)
        return out.decode().strip()

    def commit(message):
        git("add", "-A")
        git("commit", "-qm", message)

    def invoke(*args, expected=0, data=None):
        proc = subprocess.run([binary, "opencode", "blood", *args], input=data, cwd=repo, env=env,
                              capture_output=True, timeout=180)
        assert proc.returncode == expected, (args, proc.returncode, proc.stderr[:200])
        assert not list(scratch.glob("bloody-ai-*"))
        assert b"sentinel" not in proc.stdout + proc.stderr
        if expected == 2:
            assert not proc.stdout and proc.stderr
            return proc.stderr
        assert proc.stdout and not proc.stderr
        return proc.stdout

    def projected(raw, name=None):
        page = invoke("render", data=raw)
        assert page.startswith(b"<!doctype html>")
        data = page.split(b'<script id="data" type="application/json">', 1)[1].split(b"</script>", 1)[0]
        if profiles and name:
            (profiles / (name + ".json")).write_bytes(raw)
            (profiles / (name + ".html")).write_bytes(page)
        return json.loads(data)["suite"]

    git("init", "-q", "--template=", "--initial-branch=main")
    meta = ai / "package.blood"
    pin = ai / "package.lock"
    meta.write_bytes(manifest)
    (src / "fixture.blood").write_text('namespace ai;\nfn twice(n: i64) -> i64 { n + n }\ntest "offline" { assert twice(1) == 2 }\n')
    (ai / "workspace.blood").write_text("invalid sentinel")
    opts = ["--http-cache", str(cache)]
    commit("No lock")
    assert b"package.lock" in invoke(*opts, expected=2)
    pin.write_bytes(lock)
    commit("Add reviewed lock")
    assert b"--http-cache" in invoke(expected=2)
    assert b"separate" in invoke("--http-cache", str(repo), expected=2)
    invoke("--http-cache", "local", expected=2)
    # Supplying a different, empty cache must override the inherited populated one.
    empty = root / "empty"
    empty.mkdir()
    invoke("--http-cache", str(empty), expected=2)
    pin.write_text("dirty sentinel")
    before = git("status", "--porcelain")
    for flags, files in [([], ["package.blood", "package.lock", "src/fixture.blood"]),
                         (["--base", "HEAD^1", "--run"], ["package.lock"])]:
        raw = invoke(*opts, *flags)
        report = json.loads(raw)
        project = report["opencode"]
        assert project["packageLockSha256"] == LOCK and project["sourceFiles"] == 1
        assert project["safeHead"] is None
        assert report["evidence"]["change"]["files"] == files
        assert len(report["decisions"]) == 1 and report["decisions"][0]["mandatory"]
        assert report["decisions"][0]["decision"] == "run"
        if flags:
            assert project["native"] == dict(executed=1, passed=1, failed=0, failures=[])
        else:
            assert project["native"] is None
        assert "providerCatalog" not in project
        scope = projected(raw, "lock" if flags else "full")
        assert scope["packageLockSha256"] == LOCK and "providerCatalog" not in scope
        project.pop("packageLockSha256")
        invoke("render", data=json.dumps(report).encode(), expected=2)
    assert git("status", "--porcelain") == before and pin.read_text() == "dirty sentinel"
    pin.write_bytes(lock)
    meta.write_bytes(codec)
    commit("Request the shared catalog")
    assert b"--http-cache" in invoke(expected=2)
    env.update(BLOOD_AI_CATALOG_DIR="sentinel", BLOOD_AI_CATALOG_COUNT="400")
    for flags in ([], ["--run"]):
        assert b"catalog" in invoke(*opts, *flags, expected=2).lower()
    if catalog is not None:
        # Make the catalog input observable. The CLI must pass both variables
        # to the native process and ignore inherited values and dirty files.
        shared = repo / "packages/ai/src/providers/catalog"
        shared.mkdir(parents=True)
        files = sorted(catalog.iterdir())
        assert len(files) == 33
        for f in files:
            assert f.suffix == ".json" and f.is_file() and not f.is_symlink()
            (shared / f.name).write_bytes(f.read_bytes())
        meta.write_bytes(manifest)
        (src / "fixture.blood").write_text(
            'namespace ai;\n'
            'test "reads the pinned catalogs" {\n'
            '    provide { std.sys.SystemFs, std.sys.SystemEnv } {\n'
            '        let dir = std.sys.Env.var("BLOOD_AI_CATALOG_DIR") ?? ""\n'
            '        assert dir.starts_with("/")\n'
            '        assert std.sys.Env.var("BLOOD_AI_CATALOG_COUNT") == .Some("33")\n'
            '        assert std.sys.Fs.list(dir)?.len() == 33u64\n'
            '        assert std.sys.Fs.read_text("$dir/alibaba.json")?.starts_with("{")\n'
            '    }\n'
            '}\n')
        commit("Shared provider catalog")
        path = "packages/ai/src/providers/catalog"
        tree = git("rev-parse", "HEAD:" + path)
        assert tree == "594732136c2a7a89596a5ce18931db15b20454be"
        # Reconstruct the ordered commitment from fixture contents, independently of the host.
        digest = hashlib.sha256()
        size = 0
        for file in files:
            body = file.read_bytes()
            digest.update(file.name.encode() + b"\0" + hashlib.sha256(body).hexdigest().encode() + b"\0")
            size += len(body)
        expected = dict(root=path, tree=tree, sha256=digest.hexdigest(), files=len(files), bytes=size)
        meta.write_bytes(codec)
        commit("Use codec manifest")
        sample = shared / "alibaba.json"
        sample.write_text("dirty sentinel")
        for flags in ([], ["--run"]):
            raw = invoke(*opts, "--base", "HEAD^1", *flags)
            report = json.loads(raw)
            assert report["evidence"]["change"]["files"] == ["package.blood"]
            view = report["opencode"]
            assert view["packageLockSha256"] == LOCK and view["sourceFiles"] == 1
            assert view["safeHead"] is None and report["decisions"][0]["mandatory"]
            assert view["native"] == (dict(executed=1, passed=1, failed=0, failures=[]) if flags else None)
            assert view["providerCatalog"] == expected
            scope = projected(raw, "catalog" if flags else "catalog-plan")
            assert scope["providerCatalog"] == expected and scope["packageLockSha256"] == LOCK
            # Older documents at the exact same commit carry no catalog record.
            del view["providerCatalog"]
            assert "providerCatalog" not in projected(json.dumps(report).encode())
            assert sample.read_text() == "dirty sentinel"
        sample.write_bytes((catalog / sample.name).read_bytes() + b"\n")
        commit("Different bytes at the same count")
        assert b"catalog" in invoke(*opts, "--run", expected=2).lower()
        sample.unlink()
        sample.symlink_to(files[-1].name)
        commit("Symbolic catalog entry")
        assert b"catalog" in invoke(*opts, expected=2).lower()
        print("Verified committed 33-file catalog, child environment and catalog refusals")
    meta.write_bytes(manifest.replace(b"AI SDK", b"AI library", 1))
    commit("Unreviewed documentation edit")
    assert b"manifest" in invoke(*opts, "--run", expected=2)
    meta.write_bytes(manifest)
    pin.write_bytes(lock + b"\n")
    commit("Different lock")
    assert b"package.lock" in invoke(*opts, "--run", expected=2)
    pin.write_bytes(lock)
    meta.write_bytes(manifest + b"\n")
    commit("Different manifest")
    assert b"manifest" in invoke(*opts, expected=2)
    meta.write_bytes(manifest)
    pin.unlink()
    pin.symlink_to("package.blood")
    commit("Symbolic lock")
    invoke(*opts, "--run", expected=2)
    print("Verified the offline HTTP profile, both reports, explicit cache, metadata and refusal paths")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "package", "cache"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--catalog", type=Path, help="OpenCode #78044 packages/ai/src/providers/catalog")
    parser.add_argument("--save-profiles", type=Path, help="New directory for synthetic report and HTML pairs")
    args = parser.parse_args()
    if args.save_profiles:
        args.save_profiles.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="http-fixture-") as tmp:
        exercise(args.binary.resolve(strict=True), args.package, args.cache.resolve(strict=True), Path(tmp), args.catalog, args.save_profiles)
