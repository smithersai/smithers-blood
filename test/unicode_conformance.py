"""Exercise the production Unicode implementation against the published corpus."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

PINS = {
    "NormalizationTest.txt": "5019ffd530751a741900c849c0e010332f142a3612234639bd200b82138a87db",
    "UnicodeData.txt": "2e1efc1dcb59c575eedf5ccae60f95229f706ee6d031835247d843c11d96470c",
    "SpecialCasing.txt": "efc25faf19de21b92c1194c111c932e03d2a5eaf18194e33f1156e96de4c9588",
}


def data_file(directory, name):
    raw = (directory / name).read_bytes()
    assert sha256(raw).hexdigest() == PINS[name], f"Unexpected Unicode data for {name}"
    return raw.decode()


def chars(hex_points):
    return "".join(chr(int(codepoint, 16)) for codepoint in hex_points.split())


def nfc_cases(text):
    corpus = []
    for line in text.splitlines():
        fields = line.split("#", 1)[0].strip().split(";")
        if len(fields) >= 5:
            corpus.append([chars(field) for field in fields[:5]])
    return corpus


def uppercase_cases(unicode_data, special_casing):
    defaults = {}
    for line in unicode_data.splitlines():
        point, *properties, uppercase, _, _ = line.split(";")
        if uppercase:
            defaults[chars(point)] = chars(uppercase)
    for line in special_casing.splitlines():
        fields = [field.strip() for field in line.split("#", 1)[0].split(";")]
        if len(fields) >= 5 and fields[4] == "":
            defaults[chars(fields[0])] = chars(fields[3])
    return list(defaults.items())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("--asan", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    corpus = {
        "nfc": nfc_cases(data_file(args.data, "NormalizationTest.txt")),
        "uppercase": uppercase_cases(data_file(args.data, "UnicodeData.txt"), data_file(args.data, "SpecialCasing.txt")),
    }
    with TemporaryDirectory(prefix="blood-normalization-") as temporary:
        package = Path(temporary)
        (package / "package.blood").write_text(
            'Package { name: "smithers", entry: "smithers.unicode_conformance.main", caps: [.Stdio] }\n'
        )
        sources = package / "src"
        sources.mkdir()
        for name in ("unicode.blood", "unicode_data.blood"):
            shutil.copyfile(root / "packages" / "canonical" / "src" / name, sources / name)
        shutil.copyfile(root / "test/fixtures/unicode_conformance.blood", sources / "unicode_conformance.blood")
        binary = package / "unicode-conformance"
        args_ = ["blood", "build", "smithers.unicode_conformance.main", "-o", binary]
        if args.asan:
            args_.append("--asan")
        subprocess.run(args_, cwd=package, timeout=180, check=True)
        result = subprocess.run([binary], input=json.dumps(corpus, ensure_ascii=False).encode(),
                                capture_output=True, timeout=180)
        assert result.returncode == 0 and not result.stderr, result
        assert result.stdout.decode().strip() == (
            f"{len(corpus['nfc'])} NFC rows and {len(corpus['uppercase'])} uppercase rows passed"
        ), result
        print(result.stdout.decode(), end="")


if __name__ == "__main__":
    main()
