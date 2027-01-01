# Smithers UI

`smithers.ui` renders a static subset of [@smthrs/ui](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/ui) from Blood. Add `Dep { name: "ui" }` to a package. No filesystem, clock, browser or network capability is required. Ordinary text enters through `text`. Compose with `group`, call components, and use `.html()` only at the HTML body boundary.

## A run card

```blood
namespace sample;

pub fn run_card(name: str, passed: bool) -> str {
    let status = if passed { "succeeded" } else { "failed" }
    let pill = smithers.ui.status_pill(smithers.ui.StatusPillProps { status: .Some(status) })
    let header = smithers.ui.card_header(smithers.ui.group([
        smithers.ui.card_title(smithers.ui.text(name)),
        smithers.ui.card_action(pill),
    ]))
    let body = smithers.ui.card_content(smithers.ui.text("All test files were submitted."))
    smithers.ui.card(smithers.ui.group([header, body])).html()
}

test "a failed run stays visible and a file name remains text" {
    let card = run_card("<core>", false)
    assert card.contains("&lt;core&gt;") && card.contains("sui-badge-destructive")
    assert run_card("library", true).contains("sui-badge-success")
}
```

For a standalone document put [the red theme](../ui-styleguide/README.md) before `component_css()`. Use [ui-css](../ui-css/README.md) for the full cascade. The host owns the document shell and the behavior of controls.

## Component surface

| Family | Blood functions | Semantics |
| --- | --- | --- |
| Controls | `button`, `button_variants`, `loading_bar`, `progress`, `input`, `textarea`, `separator` | Buttons default to type button. A busy button stays disabled. Progress clamps the visible fill and the accessible value together. |
| State | `badge`, `badge_variants`, `status_pill`, `alert`, `alert_variants`, `alert_title`, `alert_description` | A missing status differs from an explicit empty string. Status colors and labels use the same vocabulary as the stylesheet. |
| Layout | `card`, `card_header`, `card_title`, `card_description`, `card_action`, `card_content`, `card_footer`, `empty_state`, `eyebrow`, `section_header`, `kpi_stat` | Combine typed fragments inside named slots. Preserve zero values in statistics. |
| Table | `table`, `table_header`, `table_body`, `table_row`, `table_head`, `table_cell`, `table_caption` | The outer container scrolls horizontally. Select `.Plain` for tables already inside a panel. |

Property names use snake case. The `kind` field sets the native type. The API omits arbitrary attributes, raw HTML, React hooks, event callbacks, `asChild`, hydration and browser-managed widgets. Escape labels and classes at the boundary even when nested. A carriage return becomes a numeric entity and a zero byte becomes the replacement character. An HTML fragment belongs in ordinary page content. Keep it out of URLs, style, script and attribute contexts.

## Reproduce the comparison

```sh
blood check --frozen packages/ui
blood test --guard --engine native packages/ui
blood test --guard --engine native --seeds 0:1000 -k 'generated status and label' packages/ui
python3 -B packages/ui/test/consumer.py
```

The consumer compiles this example and checks a digest of **339** complete HTML strings measured with React server rendering. These cover 112 button combinations, seven badges, 12 loading bars, 72 status pills, 14 layout examples, 14 form and separator cases and 108 progress states.

For direct comparison, set `SMITHERS` to a checkout containing the pinned commit. Use a new empty directory under an installation of its locked React 19.3.1, React DOM 19.3.1, class-variance-authority 0.7.1 and Radix dependencies. Provide the installation directory as `DEPS_ROOT`.

```sh
set -eo pipefail
work=$(mktemp -d "$DEPS_ROOT/ui-compare.XXXXXXXX")
python3 -B packages/ui/test/reference.py "$SMITHERS" "$work"
bun --no-install --no-env-file "$work/reference.tsx" | python3 -B packages/ui/test/consumer.py --oracle
```

The reference script stages the original components, class composition, status helpers and variants. It points the imports at their individual locked packages and replaces the browser style injection hook with an empty function. The consumer only depends on the public Blood module. The exact comparison covers the examples above. It makes no claim about the rest of the React package.
