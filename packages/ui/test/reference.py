"""Stage just the pinned SSR components and inert style injection."""
from pathlib import Path
import shutil
import subprocess
import sys

PIN = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
checkout, output = sys.argv[1:]
root = Path(output)
root.mkdir(exist_ok=True, parents=True)


def source(path):
    return subprocess.check_output(["git", "-C", checkout, "show", f"{PIN}:packages/smithers/ui/{path}"], text=True)


def place(name, body):
    dst = root / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(body)


files = "button badge loading alert card kpi-stat section-header table empty-state input status-pill separator progress"
for name in files.split():
    body = source("src/" + name + ".tsx")
    place(name + ".tsx", body.replace('"@smthrs/ui-css"', '"./css"').replace('"radix-ui"', '"./radix"'))
place("design/variants.ts", source("src/design/variants.ts"))
for name in ["cn", "status", "tokens", "loading-delay"]:
    place(name + ".ts", source("ui-css/src/" + name + ".ts"))
place("css.ts", 'export * from "./cn"\nexport * from "./status"\nexport * from "./loading-delay"\n')
place("styles.ts", "export function useInjectUiCss() {}\n")
place("radix.ts", 'export * as Progress from "@radix-ui/react-progress"\nexport * as Slot from "@radix-ui/react-slot"\nexport * as Separator from "@radix-ui/react-separator"\n')
shutil.copy(Path(__file__).with_name("reference.tsx"), root)
