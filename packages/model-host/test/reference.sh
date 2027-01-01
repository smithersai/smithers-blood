#!/bin/bash
# Independent, offline TypeScript reference. Supply trusted local checkouts
# and already installed dependencies. This script never invokes an installer.
set -euo pipefail
repo="${1:?Supply a trusted Smithers checkout}"
effect="$(cd "${2:?Supply the installed effect directory}" && pwd -P)"
yaml="$(cd "${3:?Supply the installed yaml directory}" && pwd -P)"
zod="$(cd "${4:?Supply the installed zod directory}" && pwd -P)"
here="$(cd "$(dirname "$0")" && pwd -P)"
revision=ab9230be5db134584945d7306f01fb7b9ed36cc0
work="$(mktemp -d "${TMPDIR:-/tmp}/model-host-reference.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
if [[ "$repo" == "-" ]]; then
  # A trusted runner can stream the same git archive on stdin.
  cat > "$work/source.tar"
else
  git -C "$repo" archive "$revision" \
    packages/smithers/{notifications,agent,agent/{model,model-host,harness,memory,registry}}/{src,package.json} \
    packages/smithers/flows/{canonical,capability,core,crypto,database,engine,flow,journal,kernel,keys,plan,patterns,jj}/{src,package.json} \
    packages/rpc/{src,package.json} \
    packages/smithers/{package.json,src/{Catalog.ts,CatalogRequest.ts,internal/backend/catalog.mvp.json}} > "$work/source.tar"
fi
cd "$work"
test "$(git get-tar-commit-id < source.tar)" = "$revision"
tar -xf source.tar
mkdir -p node_modules/@smthrs
ln -s "$effect" node_modules/effect
ln -s "$yaml" node_modules/yaml
ln -s "$zod" node_modules/zod
ln -s "$work/packages/smithers" node_modules/@smthrs/cli
ln -s "$work/packages/smithers/agent" node_modules/@smthrs/agent
ln -s "$work/packages/smithers/notifications" node_modules/@smthrs/notifications
ln -s "$work/packages/rpc" node_modules/@smthrs/rpc
for folder in "$work/packages/smithers/"{agent,flows}/*; do
  if [[ -d "$folder" && -f "$folder/package.json" ]]; then
    ln -s "$folder" "node_modules/@smthrs/$(basename "$folder")"
  fi
done
bun --no-install -e '
  for (const [name, version] of Object.entries({ effect: "4.1.1", yaml: "2.9.1", zod: "4.6.7" })) {
    if ((await Bun.file("node_modules/" + name + "/package.json").json()).version !== version)
      throw Error("requires " + name + " " + version)
  }'

# Narrow barrel exports to the exercised modules in this temporary copy.
# Extract only the timeout declarations from the harness to avoid optional
# VM/guest libraries. The actual model host, model step and RPC logic run.
echo 'export * as ModelStep from "./ModelStep.ts"' > packages/smithers/agent/src/index.ts
for name in ConfiguredModel ContextPreflight AgentTurnJournal NativeAgent AgentContext \
  AgentCommands AgentInstructions AgentToolResult DocsPages FileList FileRead FlowCard \
  FlowEdit HomeCard TodoCard TodoCommands UiInstruction; do
  printf 'export * as %s from "./%s.ts"\n' "$name" "$name"
done > packages/rpc/src/index.ts
harness=packages/smithers/agent/harness/src
sed -n '/^export const defaultModelCallMs = /p; /^export const modelCallMsFor = /,/^}/p' \
  "$harness/CellTurn.ts" > "$harness/HostTimeout.ts"
cat > "$harness/index.ts" <<'TS'
export * as CellTurn from "./HostTimeout.ts"
export * as EngineLike from "./EngineLike.ts"
export * as HarnessError from "./HarnessError.ts"
TS

# Bun does not compile the engine's optional Vibe telemetry observer.
# Disable observation only, leaving the dispatched effect unchanged.
engine=packages/smithers/flows/engine/src
echo 'export const observed = (effect: unknown) => effect' > "$engine/OfflineTrace.ts"
for source in "$engine/"{FlowEngine/Dispatch,index}.ts; do
  sed 's/StepTrace\.vibe/OfflineTrace.ts/g' "$source" > "$source.tmp"
  mv "$source.tmp" "$source"
done

cp "$here/reference.ts" .
bun --no-install reference.ts > results
test "$(wc -l < results | tr -d ' ')" = 7
while read -r hash; do
  [[ "$hash" =~ ^[0-9a-f]{64}$ ]]
  grep -qF "\"$hash\"" "$here"/../src/*tests.blood
  printf '%s\n' "$hash"
done < results
