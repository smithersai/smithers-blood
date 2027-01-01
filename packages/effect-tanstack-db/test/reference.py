"""Emit a pinned and offline oracle for the non-persistent TypeScript paths."""
import argparse
from pathlib import Path
import re
import subprocess

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
ROOT = "packages/effect-tanstack-db/src"
parser = argparse.ArgumentParser()
parser.add_argument("checkout")
parser.add_argument("--effect", default="effect")
args = parser.parse_args()
if not re.fullmatch(r"[a-zA-Z0-9./_@-]+", args.effect):
    parser.error("Invalid Effect import")


def source(name):
    code = subprocess.check_output(
        ["git", "-C", args.checkout, "show", f"{REV}:{ROOT}/{name}.ts"], text=True
    )
    code = re.sub(r'^import (?:type )?(?:\* as \w+|\{[^}]*\}) from "[^"]+"\s*$', '', code, flags=re.M)
    code = re.sub(r"^export (?:type )?\{[^}]*\} from [^\n]+$", "", code, flags=re.M)
    code = re.sub(r"^export ", "", code, flags=re.M)
    code = re.sub(r"/\*\*.*?\*/", "", code, flags=re.S)
    assert not re.search(r"^(import|export)\b", code, re.M)
    return code


def namespace(name, code, exports):
    print(f"const {name} = (() => {{\n{code}\nreturn {{ {exports} }}\n}})()")


print('import { Clock, Cause, Context, Data, Deferred, Effect, Exit, Fiber, Layer, Metric, Option, Queue, Schema, SchemaRepresentation, Stream }'
      f' from "{args.effect}"')
print("""import { BasicIndex, createCollection, createLiveQueryCollection, SyncCleanupError, getPersistedReadinessSource,
  localOnlyCollectionOptions, whenSyncAccepted, withAcceptedReceipt } from "@tanstack/db"
import * as Query from "@tanstack/db"
""")
for module in ("internal/model", "internal/telemetry", "internal/readers", "internal/journalReceipts"):
    print(source(module))
namespace("Collection", source("Collection"), "local, make")
print("const makeCollection = Collection.make")
namespace("LiveQuery", source("LiveQuery"), "make, observeSync")
namespace("Journal", source("JournalCollection"), "make")
migrations = source("Migrations")
decls = migrations[:migrations.index("interface Sql {")]
print(source("internal/schemaFingerprintDocument"))
locks = migrations[migrations.index("const canonical ="):]
namespace("Migrations", decls + locks, "registry, declared, declarationOf, check, lock, snapshot, fingerprint")
print(Path(__file__).with_name("scenarios.ts").read_text())
