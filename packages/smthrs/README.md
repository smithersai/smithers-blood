# smthrs

The 1.0 JavaScript package has two behaviors. Importing the unscoped module throws a migration notice. Running the executable forwards all arguments to the scoped CLI. Blood has no import-time evaluation. A call to `smthrs.import_legacy()` always fails with `Removed { message }`, preserving all four lines of the upstream diagnostic. Use the native CLI binary for both command names.

```sh
mkdir -p dist
blood --frozen build smithers.main -o dist/smithers-blood
ln -s smithers-blood dist/smthrs
dist/smthrs migrate --help
```

## Inspect an upgrade

Save this example as `snapshot.json`. The root identifies the source tree for the report. The CLI never opens it. Supply a complete in-memory snapshot of the files you want inspected.

```json
{
  "root": "/demo",
  "generatedAt": "2027-01-01T00:00:00Z",
  "files": [
    {
      "path": "package.json",
      "contents": "{\"dependencies\":{\"smthrs\":\"0.35.0\"}}"
    },
    {
      "path": ".smithers/workflows/review.tsx",
      "contents": "import {Task} from 'smthrs'\nexport default <Task id='review' hijack/>"
    }
  ]
}
```

```sh
dist/smthrs migrate --plan < snapshot.json > report.json
dist/smthrs migrate --plan --markdown < snapshot.json > report.md
```

The report marks `workflow:review` as blocked because the legacy task enables operator takeover. Exit zero means a readable plan was produced. Before acting, review the blocked units, unresolved work and follow-ups. No command applies a change, reads source files from disk or runs project code. The [migration library](../migrate/README.md) describes the static inspection rules, optional host evidence and apply gates.

Use an absolute POSIX `root`, relative file paths and a UTC `generatedAt` in `YYYY-MM-DDTHH:mm:ssZ` or `YYYY-MM-DDTHH:mm:ss.sssZ` format. Each file requires a path. Contents default to empty. To mark an inaccessible file, supply `"unreadable": true` and omit contents. Optional top-level fields are `flowsDir` (default `.smithers/flows`), `reportDir` (default `.smithers-migrate`) and `units` (a list of unit IDs). The CLI accepts up to 4,096 file records and 2 MiB of UTF-8 JSON. It reloads the JSON report under the library’s 2 MiB limit before emitting either format. Treat the output as project data.

Invalid input and usage return 2. I/O errors and the explicit `migrate --notice` diagnostic return 1. The legacy notice includes historical npm commands. Use the commands above for Bloody Smithers.

Run `python3 test/migration_e2e.py dist/smithers-blood` to exercise both names and this example in an empty directory.
