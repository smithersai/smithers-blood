# Unicode case and word boundaries

The pure `smithers.unicode` helpers live in `canonical`. They share a single set of generated Unicode property ranges between documentation search and the profiled CI evaluation rules. No runtime locale, filesystem or package loader is involved.

- `lowercase(text: str) -> str` implements locale-independent lowercase with context for Greek capital sigma and expansion of dotted capital I. It preserves spacing and combining marks. Identity comparisons must apply their own trimming or normalization policy first. For example, `ΟΣ` lowercases to `ος` and `ΟΣΑ` to `οσα`. The two existing lowercase forms `σ` and `ς` remain distinct.
- `letter_or_number(point: std.text.Char) -> bool` identifies Unicode letters and numbers. It excludes marks and other alphabetic symbols, including enclosed letters.

The ranges come from the previously verified documentation search tables. Each inclusive range uses two six-digit hexadecimal scalar endpoints. Blood supplies simple lowercase, mark categories and alphanumeric classification. Bun 1.4.5 supplies the additional Unicode property ranges at generation time. Reproduce the table from the workspace root with

```sh
bun --no-install --no-env-file packages/views/test/word_tables.ts | cmp - packages/canonical/src/unicode_word_tables.blood
blood --frozen test --guard --engine native packages/canonical/src/unicode_case_tests.blood
blood --frozen test --asan --engine native packages/canonical/src/unicode_case_tests.blood
```

These helpers do not authenticate reviewer identities. A host still needs a trusted identity source and an independence policy.
