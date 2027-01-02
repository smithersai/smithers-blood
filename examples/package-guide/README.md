# Package reference

Build a searchable, offline reference for one Bloody Smithers checkout. Start with `flows`, filter its declarations by **Effects**, then open **Dependencies** and select `engine`. The reverse list shows which packages use the engine. Search a full symbol such as `flows.Runtime.answer` or a test name. Press `/` to focus search and Escape to clear it.

## Build

Use a clean checkout, a populated Blood 0.0.30 package cache and a local Git revision. The three listings must describe the same tree. The generator reads local files and has no network or process capability.

```sh
mkdir -p dist
revision="$(git rev-parse HEAD)"
blood --frozen build package_guide.main -o dist/package-guide
blood --frozen pkg graph --json > dist/graph.json
blood --frozen map --sig --json --all > dist/public.json
blood --frozen test --list --json > dist/tests.json
dist/package-guide "$revision" dist/graph.json dist/public.json dist/tests.json > dist/Packages.html
dist/package-guide "$revision" dist/graph.json dist/public.json dist/tests.json --json > dist/Packages.json
```

Open `dist/Packages.html` locally. The only network links go to the two pinned GitHub source trees when you follow them. **Save index** exports the entire JSON data set, even with active filters.

## Interpret the counts

- **Workflows** and **Agent** include the root and nested workspace packages under [Smithers flows](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows) and [agent](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent). **Other Smithers** covers the other workspace members under `packages/`. Applications, release workflows and authoring fixtures are outside this scope.
- The Unmatched filter explains when all manifests have counterparts. A search with no results clears the previous package and its copy controls. Reset returns to `flows`.
- Each bar counts package names with matching native manifests. Blood reserves `std`, so `@smthrs/std` maps to `packages/std` and uses `smithers-std`. The root member is `cli` and `packages/ci` declares `smithers-ci`. **Blood only** includes extra adapters and examples. **Unmatched** lists the remaining upstream names. The entry count includes both native members and unmatched names.
- **API** uses the compiler’s public declarations under each member’s `src/`. It omits implementation entries, installed dependencies and non-package fixtures. **Implicit** identifies declarations the compiler marks public without an explicit `pub` modifier. **TS paths** groups 1,311 manifest keys into 1,056 entry points, 5 wildcard patterns, 66 package metadata entries and 184 excluded paths. A null target blocks an import, even when the key resembles a module name. In the saved index, `exports` preserves every key and `excluded` lists the null targets. A single entry point can expose many symbols. Consult [package coverage](../../PORTING.md) for behavioral gaps.
- **Tests** counts declarations in that package. Cross-package coverage, external programs and pass or fail results require separate evidence. The guide checks input structure, valid names, membership and listing completeness. It cannot authenticate the supplied revision or prove all three inputs came from it.

## Verify

Run these commands after building. The source comparison reads Git objects in an existing trusted Smithers checkout. The browser check uses an existing Playwright and Chromium installation. Set `CHROME_BIN` for a specific local executable.

```sh
blood test --guard --engine native examples/package-guide
python3 -B examples/package-guide/test/check.py dist/package-guide "$revision" dist/graph.json dist/public.json dist/tests.json
python3 -B examples/package-guide/test/reference.py /path/to/smithers dist/Packages.json
node examples/package-guide/test/browser.mjs dist/Packages.html dist/Packages.json
```
