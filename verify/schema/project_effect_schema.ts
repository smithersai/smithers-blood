const allowed = new Set(["type", "properties", "required", "items", "enum", "anyOf",
  "minimum", "minLength", "maxLength", "additionalProperties", "$ref"])

export function projectSchema(schema: any, definitions: Record<string, any>, chain: string[] = []): any {
  for (const key of Object.keys(schema)) {
    if (!allowed.has(key)) throw new Error(`Unexpected schema keyword ${key}`)
  }
  if (schema.$ref) {
    if (!schema.$ref.startsWith("#/$defs/")) throw new Error(`External schema ref ${schema.$ref}`)
    const name = schema.$ref.slice(8).replaceAll("~1", "/").replaceAll("~0", "~")
    if (chain.includes(name) || !Object.hasOwn(definitions, name)) throw new Error(`Invalid schema ref ${name}`)
    return projectSchema(definitions[name], definitions, [...chain, name])
  }
  if (schema.anyOf?.length === 2 && schema.anyOf[0].type === "number" &&
      schema.anyOf[1].type === "string" &&
      JSON.stringify([...schema.anyOf[1].enum].sort()) === JSON.stringify(["-Infinity", "Infinity", "NaN"])) {
    // fromJsonString with a numeric field validates raw JSON numbers. The schema printer's
    // codec-only string spellings for nonfinite values do not apply here.
    return projectSchema(schema.anyOf[0], definitions, chain)
  }
  const next = { ...schema }
  // Effect's Struct decoder projects only its declared members.
  delete next.additionalProperties
  if (next.properties) next.properties = Object.fromEntries(
    Object.entries(next.properties).map(([key, value]) => [key, projectSchema(value, definitions, chain)]),
  )
  if (next.items) next.items = projectSchema(next.items, definitions, chain)
  if (next.anyOf) next.anyOf = next.anyOf.map(value => projectSchema(value, definitions, chain))
  return next
}

