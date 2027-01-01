"""Catch duplicate documentation keys before the normal JSON reader discards earlier tests."""
import json
from pathlib import Path


def distinct(entries):
    pages = {}
    for key, value in entries:
        if key in pages:
            raise ValueError(f"Duplicate documentation key {key!r}. Combine its test paths in one array.")
        pages[key] = value
    return pages


def load(text):
    return json.loads(text, object_pairs_hook=distinct)


if __name__ == "__main__":
    for example in ('{"a":[],"a":[]}', r'{"a":[],"\u0061":[]}'):
        try:
            load(example)
        except ValueError as error:
            assert "Duplicate documentation key" in str(error)
        else:
            raise AssertionError("Duplicate key was silently accepted")
    assert load('{"a":["x"],"b":["x"]}') == {"a": ["x"], "b": ["x"]}
    path = Path(__file__).resolve().parents[1] / ".smithers/doc-tests.json"
    pages = load(path.read_text(encoding="utf-8"))
    print(f"Verified unique documentation keys in {path.name} ({len(pages)} entries)")
