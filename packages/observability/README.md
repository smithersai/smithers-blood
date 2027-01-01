# Observability

With Blood 0.0.30 on macOS or Linux, run `blood test --engine native` from this directory. The tests exercise a collector acknowledgement, endpoint rejection and a simulated journal failure with no external services.

Use `signal_url` to validate the collector URL, and `inspect` to check its HTTP response for signal-specific partial loss. Use `logger` and `offer` for bounded logging, then provide a `Journal` service at `flush`. Flush again before shutdown. Full queues, oversized messages and append failures increment the dropped-log metric. Operational messages must already be redacted.

This native subset includes the eight metric names and counter/gauge behavior, a synchronous journal pump with string messages and annotations, and OTLP JSON acknowledgement handling. It does not install an OpenTelemetry SDK, send HTTP, retry requests, relay browser logs or export arbitrary Effect values.
