# Repository view

`repo-view` is a capability-free Blood package for browsing an in-memory repository snapshot and reviewing unified diffs. It uses the shared `ui-styleguide` Bloody Smithers palette. Add `Dep { name: "repo-view" }` to a consumer and call `smithers.repo_view`. The host chooses which file contents and patch to disclose.

## Show a CI file

The following example renders an offline HTML document. Directory listings, file links, source line anchors and the Changes view work with fragment navigation, native disclosure controls and CSS. Selecting the repository name returns to the root listing. No script, worker, external asset or application server is required.

```blood
test "a snapshot contains a selected line, a folder and a patch" {
    let path = ".github/workflows/check.yml"
    let item = smithers.repo_view.source(path, "name: Check\non: push\n")
    let page = smithers.repo_view.render_document(smithers.repo_view.RepoView {
        name: "demo", revision: "review", files: [item],
        location: smithers.repo_view.Location { kind: .Blob, path: path.clone(), line: .Some(2) },
        tree: .Ready { paths: [path.clone()], directories: ["docs"], truncated: false },
        patch: "diff --git a/readme b/readme\n--- a/readme\n+++ b/readme\n@@ -1 +1 @@\n-old\n+new\n",
    })
    assert page.contains("id=\"rv-f0-L2\"")
    assert page.contains("id=\"rv-changes\"") && page.contains("Empty directory")
}
```

The tree accepts repository-relative, slash-separated paths, explicit directories and a truncation flag. `navigation` returns ordered paths, open folders, directory entries, and the current state. A truncated listing can include a separately supplied active file when no file ancestor or directory conflicts. A completed tree keeps unlisted source bodies out of the rendered document. A repeated source key uses the first body. For binary or large content, supply `File.Binary` or `File.TooLarge` with the byte size. The package never opens a file or resolves a URL on the host.

- `render_document` includes a restrictive content security policy, light and dark palettes and responsive layout. `render_view` gives a fragment. Add `styles()` once and keep one repository per page so document IDs stay unique. The fragment selectors require CSS `:has()`. Use `source_html` and `diff_html` for individual cards under an element with class `rv`.
- Source selection and mark columns are one-based. Columns count UTF-16 units. `line_anchor(file_id, line)` builds a fragment ID from the zero-based source index in `RepoView.files`. Standalone `source_html` accepts a separate ID. Annotations, cursor positions and symbol, error, warning and info marks are typed. Problem ranges cover token starts for at most 200 columns. `move_cursor` accepts host symbols or tokens from `code_symbols`.
- `parse_unified_file` and `parse_hunks` retain available rows and flag partial input. `patch_to_code_view_items` rejects malformed hunk counts, retains repeat occurrences as `path//2` and tries current names before previous names. Plain unified filenames keep their actual prefixes. The Git format drops one side prefix. `select_items` reuses parsed rows. `Layout.Split` stacks deletions before additions on narrow screens. `Layout.Inline` always uses one column.
- `resolve_link` interprets a repository-relative Markdown path. The separate upstream `safe_html_url` and `navigable_link` predicates classify schemes only. The renderer emits exclusively local fragment destinations. HTML and Markdown are shown as source. Directional controls and nonprinting bytes are made visible. The host must limit input sizes and supply only shareable data. Hidden panes still contain the files and patch the host supplied.

## Calculate an edit without writing a file

```blood
test "editor changes preserve CRLF outside and inside inserted text" {
    let base = "one\r\ntwo"
    let doc = smithers.repo_view.Document { file_id: "review", value: base.clone() }
    let tx = smithers.repo_view.Transaction {
        file_id: "review", base: base.clone(),
        changes: [smithers.repo_view.Change { from: 4, to: 7, insert: "2\n3" }],
        selection: smithers.repo_view.Selection { anchor: 7, head: 4 },
    }
    let edit = smithers.repo_view.apply_edit(doc, tx)?
    assert edit.value == "one\r\n2\r\n3" && edit.base == base
    assert edit.selection.anchor == 9 && edit.selection.head == 5
}
```

Offsets for edits and selections are zero-based UTF-16 units. Each line break counts once in the editor. `file_text` maps between that coordinate system and file offsets. An offset inside CRLF snaps left. `apply_edit` takes ordered, nonoverlapping editor changes on the original base and a selection in the resulting editor text. It returns the new value and selection in file offsets. It rejects read-only, stale file ID or base, overlapping or out-of-range edits and half-surrogates. `peer_changes` compares two snapshots around the selection, with at most eight replacements. Use LF-normalized snapshots to feed those offsets to editor transactions.

## Scope and verification

The behavioral reference is Smithers `ab9230be5db134584945d7306f01fb7b9ed36cc0`, `packages/smithers/ui/repo-view` and the adjacent `ui/src/diff-paginate.ts`. The Blood view uses a small lexical highlighter, independent of the extension mapping. The latter comes from `@pierre/diffs` 1.7.3 with the two registered custom extensions. The default name ordering follows English for printable ASCII with a deterministic byte fallback outside that range. The renderer targets ordinary repository paths and UTF-8 Git/unified text. Combined merge patches, binary payload decoding, Shiki grammars, live previews, collaboration widgets, CodeMirror history and automatic scroll restoration are outside this package. Changesets and cursor navigation are pure values for a host to apply.

From the workspace root with Blood 0.0.30 and a working AddressSanitizer toolchain, run

```sh
blood check --all-errors packages/repo-view/src
blood lint packages/repo-view/src
blood test --guard --engine native --all-reaching packages/repo-view/src
blood test --asan --engine native --all-reaching packages/repo-view/src
python3 packages/repo-view/test/consumer.py
```

The consumer builds both examples as a new package with zero capabilities. The optional preview harness grants only stdout to its separate example. The browser regression uses an existing Playwright and Chromium installation in an ephemeral offline context.

```sh
python3 packages/repo-view/test/consumer.py --preview > /tmp/repo-view.html
node packages/repo-view/test/browser.mjs /tmp/repo-view.html
```

With Node 26 and trusted local inputs, run the independent reference check below. The test extracts the pinned pure functions into a temporary directory and invokes the real Pierre parser. It compares 15 JSON result digests with the Blood fixtures and regenerates the extension lookup for a byte comparison. It installs nothing and performs no network requests.

```sh
bash packages/repo-view/test/reference.sh "$SMITHERS_CHECKOUT" "$PIERRE_PACKAGE"
```

`PIERRE_PACKAGE` points to the installed `@pierre/diffs` 1.7.3 package directory containing `package.json` and `dist`. An exact uncompressed Git archive of the pinned source can also be piped to the checker with `-` in place of the checkout path.
