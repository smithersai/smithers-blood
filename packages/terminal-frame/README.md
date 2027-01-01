# terminal-frame

`smithers.terminal_frame` is the read-only, offline Blood port of Smithers
`@smthrs/terminal-frame` at `ab9230be5`. It projects a recorded byte stream
into a transcript, maps visible URL labels to terminal cells, and models
the frame handshake and UI notifications as typed data. The browser
output is a static snapshot with an empty iframe sandbox. There is no
executable runtime in the document.

The package uses `canonical` to reject ambiguous JSON, the Paper palette
from `ui-styleguide`, and the pinned base stylesheet from `ui-css`. All
four packages declare zero host capabilities.

## Example

Add `Dep { name: "terminal-frame" }` to your package. This test is also
the independent, zero-capability public consumer. The source number and
nonce are synthetic values for a single local recording.

```blood
namespace frame_example;

test "inspect a recorded stream without opening a terminal" {
    let options = smithers.terminal_frame.Options { theme: .Dark, screen_reader_mode: true }
    let page = smithers.terminal_frame.session(options, 36)?
    assert page.mount(1, "recording-01")?.is_none()
    let hello = r#"{"jsonrpc":"2.0","id":"smithers-terminal","method":"terminal/initialize","params":{"nonce":"recording-01"}}"#
    let .Some(connection) = page.initialize(1, hello, false) else { assert false; return }
    assert connection.answer.result.read_only

    let first = std.bytes.of_str("Checking\r\u{1b}[2K\u{1b}[32mPassed")
    let last = std.bytes.of_str("\u{1b}[0m\r\nhttps://example.test/guide")
    assert page.write(connection.port, first.view_of())?
    assert page.write(connection.port, last.view_of())?
    assert page.output().text() == "Passed\nhttps://example.test/guide"

    let links = smithers.terminal_frame.links_at(page.output().rows(), 2)?
    assert links.len() == 1 && links[0].range.start.x == 1
    let prompt = smithers.terminal_frame.LinkPrompt.new()
    let action = page.output().activate(mut prompt, links[0].range.start, true)?
    assert action == .Request { url: "https://example.test/guide" }

    let markup = page.render("Check output")?
    assert markup.contains("sandbox=\"\"") && !markup.contains("<script")
    assert page.hide().is_some()
    assert !page.write(connection.port, first.view_of())?
}
```

For raw output without session events, call `transcript(columns, scrollback)`,
append byte slices with `write`, then call `finish`. Read `text()` for the
logical lines or `rows()` for the physical cells. Use `document(viewer,
title, options)` to produce a self-contained HTML document. Render a
session before calling `hide` to obtain the sandboxed iframe variant.
The embedding container should have an explicit height.

## Protocol and ownership

- `accepts_initialize` and `decode_frame_message` inspect JSON-RPC 2.0.
  The initializer requires the request id, method, and mounting nonce.
  The decoder recognizes input, unsigned nonzero 16-bit dimensions,
  Command/Ctrl+K with optional Shift, and bounded HTTP(S) link metadata.
  Its decoded shapes use the upstream method names and camelCase keys.
- The host supplies the independently known source-window identifier,
  unique mount nonce, focus, activation, and trust flags. Never infer
  those values from a received payload. The session permits one
  initialization per mount. Replacement and hiding return the retired
  port once. Earlier writers and notifications are ignored. A pending
  focus request survives the handshake only while the frame remains
  focused. Blur or replacement clears it.
- `configure` supplies new theme and screen-reader settings. The answer
  always sets `readOnly` to true. The pure decoder can inspect recorded
  input for protocol tests. `Session.route` cannot emit input. It produces
  only resize, shortcut, or user-activated link observations. Resize is
  informational and does not reflow the recorded grid.
- `links_in` reports JavaScript UTF-16 offsets. `links_at` accepts terminal
  rows, counts occupied columns, skips early wrap padding before a wide
  character and retains actual typed spaces. Coordinates are one-based.
  Pass explicit `Row` and `Cell` values when a recording includes exact
  terminal widths.
- `Transcript.activate` looks up a destination by clicked position. The
  lower-level `LinkPrompt.activate` accepts a recorded range and URL from
  a trusted host. An overlapping visible URL naming a different host
  or nondefault port requires a second trusted confirmation. This port
  also requires confirmation if an overlapping HTTP-like label is too
  ambiguous to parse, such as a host with an out-of-range port. A second
  click from a double-click cannot confirm. Hovering a different link
  or dismissing the prompt clears it. Every outcome is data, including
  `Request`. Neither the library nor its markup follows a link.

## Rendering and limits

| Area | Contract |
| --- | --- |
| Input records | At most 1,048,576 UTF-16 units each. `input_chunks` preserves surrogate pairs. JSON messages are bounded at 8 MiB, 4,096 values and depth 32. Ambiguous members and malformed surrogate escapes are refused. |
| URL labels | The normal limit is 2,048 UTF-16 units. The confirmation comparison also checks longer visible labels. The URL parser requires explicit HTTP(S) separators and excludes user information, controls, backslashes and ambiguous spellings. Its conservative validation can differ from a browser's WHATWG parser. |
| Transcript | At most 4 MiB of output per recording. A write over budget fails before changing the transcript. Columns must be 2 through 4,096. The visible buffer retains the current row and up to 1,000 prior rows, limited further by a 262,144-cell budget. |
| Text | UTF-8 decoding survives partial messages. Invalid sequences use the replacement character. A final incomplete glyph appears on `finish`. Line feed starts a fresh line at column one. Carriage return, backspace, tabs, horizontal cursor movement, and line erasure support progress output. |
| Styling | Basic SGR emphasis, 16-color, indexed and true-color foregrounds and backgrounds are supported. OSC 8 labels can reference up to 4,096 destinations in a recording. Clipboard and other unsupported string controls are discarded. Directional overrides are replaced. |
| HTML | Titles are bounded to 4,096 bytes. Rendered documents and wrappers are limited to 8 MiB. Markup escapes terminal text, titles and the outer `srcdoc` attribute separately. Only built-in palette values and numeric color channels enter style rules. OSC destinations stay out of the HTML. |

The grid approximates stock xterm column widths for common combining
marks and wide characters. It does not implement full Unicode grapheme
layout, vertical cursor addressing, alternate-screen state or a PTY.
The view preserves logical line breaks and lets the browser wrap long
lines to the available width. The upstream React mount, xterm runtime,
window messaging, live resizing, writable input, clipboard and navigation
are intentionally outside this port. The typed session models replay.
The host remains responsible for source identity and permissions.

## Verification

Use Blood 0.0.30. Configure the native AddressSanitizer run with LLVM 23.

```sh
suite=packages/terminal-frame
blood check --all-errors "$suite"
blood lint "$suite"
blood test --guard --engine native --all-reaching "$suite"
blood test --asan --engine native --all-reaching "$suite"
blood test --guard --engine native --seeds 0:128 -k "generated boundaries" "$suite"
python3 "$suite/test/consumer.py"
```

For differential verification, set `SMITHERS` to a local checkout
containing `ab9230be5db134584945d7306f01fb7b9ed36cc0`. The emitter reads
the pinned protocol, frame stylesheet, Paper theme and original
wrapped-line, link-provider and activation functions. A small synthetic
buffer supplies cell widths and text. The harness runs no frame runtime.
Only the inputs go to the independent Blood executable.

```sh
suite=packages/terminal-frame/test
tmp=$(mktemp -d)
trap 'rm -f "$tmp/oracle.ts" && rmdir "$tmp"' EXIT
python3 "$suite/reference.py" "$SMITHERS" > "$tmp/oracle.ts"
bun --no-install --no-env-file "$tmp/oracle.ts" | python3 "$suite/consumer.py" --oracle
```

The checks compare 210 messages, 11 initializers, 71 URL scans, 72
wrapped buffers with cell ranges and link decisions, four theme and
accessibility combinations, and the exact frame CSS.

For the browser proof, provide a preinstalled Playwright module through
`NODE_PATH` and a Chromium executable through `CHROME_BIN`. Run
`python3 packages/terminal-frame/test/consumer.py --browser`. This loads
only the consumer's synthetic local document. It inspects both palettes
at eight widths from 320 through 1,440 pixels with page scripts disabled
and the browser offline. Read-only DOM snapshots check the text, styles,
sandbox, access attributes, absence of active elements, and layout. Click
and key events must leave the text and frame URL unchanged. No browser
installation or download occurs.
