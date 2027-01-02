// Writes src/api/schema.ts from openapi.json. With --check it only compares.
// Every property counts as present, because the server always fills in its defaults.
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

interface Schema {
  $ref?: string
  type?: string
  const?: unknown
  enum?: unknown[]
  anyOf?: Schema[]
  oneOf?: Schema[]
  items?: Schema
  prefixItems?: Schema[]
  properties?: Record<string, Schema>
  additionalProperties?: Schema | boolean
  description?: string
}

const source = fileURLToPath(new URL('../openapi.json', import.meta.url))
const target = fileURLToPath(new URL('../src/api/schema.ts', import.meta.url))

function type(schema: Schema): string {
  if (schema.$ref) return schema.$ref.split('/').at(-1)!
  if (schema.const !== undefined) return JSON.stringify(schema.const)
  if (schema.enum) return schema.enum.map((value) => JSON.stringify(value)).join(' | ')
  const choices = schema.anyOf ?? schema.oneOf
  if (choices) return [...new Set(choices.map(type))].join(' | ')
  if (schema.type === 'array') {
    if (schema.prefixItems) return `[${schema.prefixItems.map(type).join(', ')}]`
    const item = schema.items ? type(schema.items) : 'unknown'
    return item.includes('|') ? `(${item})[]` : `${item}[]`
  }
  if (schema.type === 'object') {
    const values = schema.additionalProperties
    return `Record<string, ${typeof values === 'object' ? type(values) : 'unknown'}>`
  }
  const plain: Record<string, string> = {
    string: 'string',
    number: 'number',
    integer: 'number',
    boolean: 'boolean',
    null: 'null',
  }
  return plain[schema.type ?? ''] ?? 'unknown'
}

function write(): string {
  const { components } = JSON.parse(readFileSync(source, 'utf-8')) as {
    components: { schemas: Record<string, Schema> }
  }
  const parts = ['// Written by tools/types.ts from openapi.json. Do not edit.', '']
  for (const [name, schema] of Object.entries(components.schemas)) {
    if (!schema.properties) {
      parts.push(`export type ${name} = ${type(schema)}`, '')
      continue
    }
    if (schema.description) parts.push(`/** ${schema.description.replaceAll(/\s+/g, ' ')} */`)
    parts.push(`export interface ${name} {`)
    for (const [key, value] of Object.entries(schema.properties)) parts.push(`  ${key}: ${type(value)}`)
    parts.push('}', '')
  }
  return parts.join('\n')
}

const text = write()
if (process.argv.includes('--check')) {
  if (readFileSync(target, 'utf-8') !== text) {
    console.error('src/api/schema.ts does not match openapi.json. Run: npm run types')
    process.exit(1)
  }
} else writeFileSync(target, text)
