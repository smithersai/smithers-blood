# Smithers UI styleguide

`ui-styleguide` supplies the Paper theme from [Smithers ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/ui/ui-styleguide). The Bloody Smithers edition adds a red accent for light and dark surfaces. Both themes include semantic states, a terminal palette, syntax IDs and reduced motion preferences. No host capabilities are required.

## Compose a page

Add `Dep { name: "ui-styleguide" }` to your Blood package. The following example emits a complete stylesheet for a standalone document. Place the result inside a style element. Set `data-theme="dark"` or `data-theme="light"` on the document root to override the operating system preference.

```blood
namespace example;

pub fn styles() -> str fails { smithers.ui_styleguide.Invalid } {
    let theme = smithers.ui_styleguide.bloody()
    smithers.ui_styleguide.standalone_theme_css(theme)?
}

test "Bloody Smithers includes both modes" {
    let css = styles()?
    assert css.contains("--brand:#bd0c2a") && css.contains("--brand:#ff8c9d")
}
```

## Public API

| TypeScript | Blood | Contract |
| --- | --- | --- |
| `themeRegistry`, `findTheme`, `DEFAULT_THEME_KEY` | `theme_registry()`, `find_theme`, `default_theme_key` | Paper stays the sole upstream registry entry. Each call returns fresh values. Choose `bloody()` explicitly for the red theme. |
| `themeCss`, `serializeThemeVariant` | `theme_css`, `serialize_theme_variant` | Check palette names, token forms and scheme. Emit the original cascade and stable property order. |
| `workflowUiPrimitiveCss`, `workflowUiThemeCss`, `workflowUiLayoutCss`, `workflowUiStyles` | `workflow_ui_primitive_css()`, `workflow_ui_theme_css()`, `workflow_ui_layout_css`, `workflow_ui_styles()` | Compose the shared controls, token declarations and workflow layout. Pass a typed theme to the two functions that include tokens. |
| `standaloneThemeCss`, `reducedMotionCss` | `standalone_theme_css()`, `reduced_motion_css` | Standalone element rules and motion preferences |
| `mixChannels`, `mixColors` | `mix_channels`, `mix_colors` | Exact sRGB channels or a rounded hex string. Valid input alpha is ignored. |
| `contrastRatio`, `contrastRatioOf` | `contrast_ratio`, `contrast_ratio_of` | Require opaque hex colors or finite channels in the range 0–255. Composite translucent fills first. |

The type names `SmithersTheme`, `TerminalPalette`, `ThemeSyntaxId`, `ThemeVariantTokens`, `Rgb`, `PaletteThemeCssOptions` and `SerializeThemeVariantOptions` preserve their source roles. Blood represents RGB channels as named fields. The serializer enforces the original grammar for colors, channel triples and shadow recipes. It does not evaluate layout, load fonts, run a syntax highlighter or validate the contrast of arbitrary edits.

## Verify

```sh
blood test --guard --engine native packages/ui-styleguide
blood test --guard --engine native -k 'exact unrounded swatches' --seeds 86573:1000 packages/ui-styleguide
bash packages/ui-styleguide/test/reference.sh "$SMITHERS"
```

The last command uses Node 26, Blood 0.0.30 and a local Git checkout containing the pinned Smithers commit. It compares eight complete sheets or declarations byte for byte, then checks 2,554 color cases and 727 token decisions. The source project's own contrast table covers 60 foreground and background pairs per mode. The lowest measured ratios for the red theme are **5.13** in light mode and **5.28** in dark mode.

Paper tokens, component rules and layout rules are adapted from the pinned Smithers workspace under the [MIT license](../../LICENSE). The terminal colors and syntax IDs preserve its generated Night Owl pair.
