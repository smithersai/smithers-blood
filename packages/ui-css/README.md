# Smithers component CSS

`ui-css` carries the [pinned Smithers component styles](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/ui/ui-css) into Blood. Add `Dep { name: "ui-css" }` to the consumer package. No capabilities, browser runtime or JavaScript build is required.

## Render a status

```blood
namespace demo;

priv fn state() -> str {
    let status = "awaiting_human"
    let label = smithers.ui_css.format_status(status)
    let color = smithers.ui_css.status_color(status)
    "$label · $color"
}

test "the approval state uses the warning palette" {
    assert state() == "Needs attention · var(--warning, #815100)"
    assert smithers.ui_css.status_class("awaiting_human") == .Warn
    assert !smithers.ui_css.is_terminal_run_status("awaiting_human")
}
```

For a complete page, add `ui-styleguide` as a direct dependency too. Emit `smithers.ui_styleguide.workflow_ui_theme_css(smithers.ui_styleguide.bloody())?` first, then `smithers.ui_css.smithers_ui_css()`. The first sheet selects the red palette. The second uses those CSS variables and preserves Paper fallback values. Individual sheets such as `button_css`, `badge_css` and `run_page_css` are available separately. The full component cascade ends with the styleguide's reduced-motion guard. The terminal and generated-frame sheets are opt-in.

| Upstream | Blood behavior |
| --- | --- |
| `tokens`, `statusColors` | `tokens()` returns the 57 named token expressions. `status_colors()` returns a fresh map of 67 aliases. |
| `normalizeStatus`, `formatStatus` | `normalize_status` trims, lowercases and changes underscores to hyphens. `format_status` applies house labels or capitalizes the remaining words. |
| `statusClass`, `hasStatusTone`, `statusColor` | `status_class` distinguishes five tones. `has_status_tone` separates recognized neutral states from the neutral fallback. `status_color` returns the CSS expression. |
| `isTerminalRunStatus` | `is_terminal_run_status` checks the explicit set of 18 terminal statuses. A warning color alone does not determine completion. |
| `cn` | `cn` takes a vector of JSON values. It preserves nested list order, repeated classes, conditional dictionary keys and ECMAScript numeric key order. Only JSON data is supported. |
| `DataAttributes` | `data_attributes` validates a JSON object of scalar attributes. `html()` renders quoted attributes with a leading space. Use lowercase ASCII names beginning with `data-` and omit absent values. |

Treat status labels and composed class names as text. Escape them when writing HTML. Unknown labels follow Blood's Unicode lowercase mapping, with explicit dotted-I handling. Locale-specific casing can differ from the JavaScript host. Objects with prototypes, getters and JavaScript iterators are outside this API.

## Verify

```sh
blood test --guard --engine native packages/ui-css
blood test --guard --engine native -k 'published status aliases' --seeds 87171:1000 packages/ui-css
bash packages/ui-css/test/reference.sh "$SMITHERS"
```

The reference uses a local Git checkout of Smithers containing `ab9230be5`, Node 26 and Blood 0.0.30. It compiles an independent client and compares all 93 static exports, 278,140 bytes of combined CSS, 1,286 status records and 1,006 class compositions. The package preserves the [Smithers license](../../LICENSE) and the original xterm.js MIT notice inside its terminal sheet.
