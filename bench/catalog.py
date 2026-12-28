"""Benchmark the compiled offline catalog replay command on Linux and macOS."""

import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import time


def fixture(count):
    records = []
    expected = {"_tag": "flows", "items": []}
    for i in range(count):
        visible = [
            {"flowId": f"project/{i}/{j}", "description": f"Build {j} 雪",
             "inputSchema": {"type": "string"}}
            for j in range(100)
        ]
        expected["items"].extend(visible)
        hidden = {"flowId": f"system/{i}", "description": "hidden"}
        page = {"_tag": "flows", "items": [hidden, *visible]}
        record = {"page": page}
        if i:
            record["cursor"] = f"cursor/{i}"
        if i + 1 < count:
            page["nextCursor"] = f"cursor/{i + 1}"
        records.append(record)
    return json.dumps(records[::-1], ensure_ascii=False).encode(), expected


def measure(binary, pages):
    payload, expected = fixture(pages)
    samples = []
    for _ in range(10):
        start = time.perf_counter_ns()
        result = subprocess.run(
            [binary, "catalog", "replay"], input=payload, capture_output=True,
            timeout=30, check=True,
        )
        elapsed = time.perf_counter_ns() - start
        if result.stderr or json.loads(result.stdout) != expected:
            raise RuntimeError(f"incorrect replay for {pages} pages")
        samples.append(elapsed)
    samples = samples[1:]
    print(f"pages={pages} flows={len(expected['items'])} input_bytes={len(payload)} "
          f"median_ns={statistics.median(samples)} samples_ns={samples}")


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve()
    for count in (1, 16):
        measure(executable, count)
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    print(f"children_max_rss_bytes={peak if sys.platform == 'darwin' else peak * 1024}")
