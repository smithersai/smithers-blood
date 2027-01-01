# Repository views

`views` ports the offline data contracts of `@smthrs/views`. It reads a
repository home, indexes supplied documentation, interprets local UI events
and renders typed Blood components. The package has no host capabilities.
Add `Dep { name: "views" }` to a Blood workspace package.

## A local release dashboard

Run this from the workspace root with Python 3.10+ and Blood 0.0.30.

```sh
python3 packages/views/test/reference.py --preview > dashboard.html
```

The command builds this example in an isolated consumer and prints one
self-contained HTML document. Open it locally. Use Tab and Enter to expand
a run or documentation entry. The project, counts and results are synthetic.
Replace the values with your own snapshots or use `home.read(text)` for a
repository's `.smithers/home.json`.

```blood
namespace sample;

pub fn dashboard() -> str fails { smithers.views.presentation.Error } {
    let home = smithers.views.home.declare([
        smithers.views.home.Section { blocks: [
            .Hero {
                tagline: .Some("Release review"),
                title: "Atlas 2.4",
                text: .Some("One check needs attention before the release candidate is ready."),
            },
            .Stats { stats: [
                smithers.views.home.Stat { label: "Checks passed", value: "31 / 32" },
                smithers.views.home.Stat { label: "Open issues", value: "2" },
                smithers.views.home.Stat { label: "Changes", value: "18" },
                smithers.views.home.Stat { label: "Reviewers", value: "3" },
            ] },
        ] },
        smithers.views.home.Section { blocks: [
            .Runs { title: .Some("Latest checks") },
            .Issues { title: .Some("Open issues") },
        ] },
    ])
    let guide = "# Release handbook\n> How to prepare and publish a release.\n## Checks\n- [Update snapshots](snapshots.md): Compare the changed components first.\n- [Review the package](review.md): Inspect the build manifest.\n## Publishing\n- [Cut a release](publish.md): Follow the release checklist."
    let docs = smithers.views.docs.parse(guide, "https://docs.example.test/llms.txt")
    let repo = smithers.views.presentation.Repository {
        name: "example / atlas", revision: .Some("release/2.4"), docs: .Some(move docs),
        runs: .Some([
            smithers.views.presentation.Row {
                title: "Visual regression", detail: .Some("ui / snapshots"), status: .Some("Failed"), tone: .Danger,
                note: .Some("The compact navigation changed at 390 px. Review the new spacing before updating the snapshot."),
            },
            smithers.views.presentation.Row {
                title: "Package build", detail: .Some("build / release"), status: .Some("Passed"), tone: .Success,
                note: .Some("All six packages built successfully."),
            },
            smithers.views.presentation.Row {
                title: "Documentation", detail: .Some("docs / examples"), status: .Some("Passed"), tone: .Success,
                note: .Some("All examples compiled."),
            },
        ]),
        issues: .Some([
            smithers.views.presentation.Row { title: "Review mobile navigation", detail: .Some("#418"), status: .Some("In review") },
            smithers.views.presentation.Row { title: "Update the migration guide", detail: .Some("#421"), status: .Some("Open") },
        ]),
    }
    smithers.views.presentation.dashboard(home, repo)?
}
```

## A local state change

The bridge interprets a supplied JSON message. The caller retains the returned
rate window and supplies the next time in milliseconds. Only a `State` verdict
enters the component reducer. A `Message` verdict carries the declared label and
typed form values back to the caller. The package never sends it anywhere.

```blood
namespace sample_choice;

priv layer Choice: smithers.views.presentation.Component {
    fn render(props: std.json.Value, state: std.json.Value)
        -> smithers.views.presentation.Fragment fails { smithers.views.presentation.Error } {
        let .Some(label) = props.as_str() else { fail smithers.views.presentation.Error.InvalidInput }
        let .Some(name) = state.as_str() else { fail smithers.views.presentation.Error.InvalidInput }
        smithers.views.presentation.element(.P, [smithers.views.presentation.text("$label $name")?])?
    }
    fn reduce(state: std.json.Value, event: smithers.views.interactions.Event)
        -> std.json.Value fails { smithers.views.presentation.Error } {
        if event.name != "pick" { fail smithers.views.presentation.Error.InvalidEvent }
        if event.arg is .Some(item) { return .Str { value: item.clone() } }
        state.clone()
    }
}

pub fn choose() -> smithers.views.presentation.Interacted fails { smithers.views.presentation.Error } {
    let .Some(events) = smithers.views.interactions.read(r#"{"pick":{"kind":"state"}}"#) else {
        fail smithers.views.presentation.Error.InvalidInput
    }
    let wire = r#"{"jsonrpc":"2.0","method":"smithers/interaction","params":{"event":"pick","arg":"Guide"}}"#
    let received = smithers.views.bridge.receive(wire, events, [], 1000.0)
    provide { Choice } {
        smithers.views.presentation.interact(.Str { value: "Page" }, .Str { value: "Home" }, received.verdict)?
    }
}
```

The example returns `"Guide"` and `<p>Page Guide</p>` together. A rejected
event, oversized state or failed render returns a typed error and leaves the
caller's previous state alone.

## Public API

All modules below live under `smithers.views`.

| Module | Entry points | Contract |
| --- | --- | --- |
| `home` | `read`, `declare`, `valid_block`, `visible`, `sees`, `widen` | All 16 block variants, a flat block list or sections, title and path validation, audience order and contributor defaults. Unknown block kinds count as skipped. A malformed known block invalidates the home. |
| `docs` | `parse`, `find`, `search` | Parse supplied `llms.txt`, skip fenced examples, resolve balanced Markdown links against the HTTP(S) index URL, keep the first same-origin page at each path and rank results using the four upstream field weights. |
| `interactions` | `read`, `declare`, `parse`, `format`, `lookup` | Up to 32 named state or message declarations. Only the first colon splits the event. Missing and empty arguments remain distinct. |
| `bridge` | `receive`, `inline_frame_height`, `accept_initialize`, `initialize_result`, `host_context_changed` | Pure wire handling for JSON text. Enforce value types, names, serialized UTF-8 lengths and the sliding ten-event window. The caller supplies mount markers, surface identity and the clock. |
| `presentation` | `text`, `element`, `join`, `render`, `interact`, `dashboard` | Escape text into opaque fragments, compose a closed set of static tags, render a caller-supplied native component or build a standalone document. |

`dashboard` widens the viewer when `contributors` is `anyone`, then renders
the sections visible to that viewer in declaration order. A first untitled
section containing only a hero or stats spans the page. `Repository` carries
the current viewer, optional branch or revision, document index, Markdown
sources keyed by path, typed fragments keyed by flow name and four optional
row lists. `.None` displays “No snapshot supplied”. `.Some([])` displays “No
entries”. Optional notes expand with native HTML disclosures. `docs_query`
filters the documentation sidebar to the twelve best hits. An empty query
shows the first twelve pages. The Bloody styleguide follows the operating
system unless `Repository.theme` specifies light or dark.

## Boundaries

* This is a native presentation subset. It does not load JavaScript, run
  guest modules, fetch URLs, render arbitrary HTML or launch flows. Links
  display their destinations as text. Markdown is shown as source. App,
  action and prompt declarations display local references. Bridge envelopes
  transport strings as data and do not mount browser frames.
* Home and interaction validation counts UTF-16 units. Documentation titles
  and summaries truncate at a whole Unicode scalar if the JavaScript cutoff
  would split a surrogate pair. Search takes an unsigned limit. The parser
  accepts at most 1,000 unique page paths. Search results preserve source
  order for ties.
* Wire readers additionally reject duplicate members, unpaired surrogates,
  JSON over 2 MiB, more than 100,000 values or nesting beyond 128. Components
  bound JSON props to 256 KiB, state to 16 KiB and rendered HTML to 512 KiB.
  A dashboard uses the same HTML bound and limits its search field to 256
  UTF-16 units.

## Verification

```sh
blood lint packages/views/src
blood test --guard --engine native --all-reaching packages/views/src
blood test --asan --engine native --all-reaching packages/views/src
python3 packages/views/test/reference.py "$SMITHERS" "$SMITHERS/node_modules"
```

For the differential check, set `SMITHERS` to a trusted local Git checkout
containing `ab9230be5db134584945d7306f01fb7b9ed36cc0`. It requires Bun and a
local Effect 4.1.1 package. The runner builds a separate consumer with only
`views` as a direct dependency. It compiles both examples and executes the
state change before comparing the original Home, Interactions, Bridge and
pure Docs functions. The harness excludes the HTTP modules and substitutes
Bun's UTF-8 byte counter in the upstream JSON-length helper. Native tests
cover static rendering, application state and HTML limits separately.

An optional browser check uses an existing Playwright and Chrome installation.
Set `CHROME_BIN` if Playwright has no default browser. It loads only the
generated file with page JavaScript disabled and exercises native disclosures
at 13 widths in both palettes.

```sh
node packages/views/test/dashboard.mjs dashboard.html
```

Search uses the [shared Unicode helpers](../canonical/CASE.md) in
`canonical` for contextual sigma, dotted I and word boundaries. With Bun
1.4.5, `test/word_tables.ts` regenerates `../canonical/src/unicode_word_tables.blood`.
