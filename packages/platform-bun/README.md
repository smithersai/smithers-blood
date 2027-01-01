# Bun host

The Blood package `platform-bun` exposes `platform_bun.environment` for the CI environment allowlist and `platform_bun.run` for Bun argument-vector execution. Both take their effects from the host.

## Replace an existing UTF-8 file

```blood
platform_bun.replace_file_string("build.sh", before, after)?
```

Provide `std.sys.Fs`. The replacement stages a private sibling, restores the original permission bits through its open file descriptor, flushes the file, checks the expected text again and renames it. A directory flush makes the rename durable. A shared script with mode `0775` stays group-writable even under umask `0077`. Only the low nine permission bits transfer to the new file.

Handle `platform_bun.FileChanged` by reading the latest file and reconciling the edit. This check is optimistic. Another writer could act between the last read and the rename. A retry with the desired bytes already in place flushes the file and its parent without replacing the inode.

The [filesystem tests](src/mode_tests.blood) cover native permissions and a competing edit. The [host tests](src/host_tests.blood) cover replay and the environment allowlist. Run `blood test --guard --engine native packages/platform-bun/src/` from the workspace root.
