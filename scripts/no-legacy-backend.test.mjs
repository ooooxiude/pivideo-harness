import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import { join } from 'node:path'
import test from 'node:test'

const root = new URL('../', import.meta.url)
const fixedFiles = [
  'README.md',
  'client/README.md',
  'extension/README.md',
  'server-python/README.md',
  'scripts/dev-up.sh',
  'pi-agent/src/server.ts'
]
const docs = (await readdir(new URL('../docs/', import.meta.url)))
  .filter(name => name.endsWith('.md'))
  .map(name => `docs/${name}`)
const backendSource = [
  ...(await readdir(new URL('../server-python/app/', import.meta.url)))
    .filter(name => name.endsWith('.py'))
    .map(name => `server-python/app/${name}`),
  ...(await readdir(new URL('../server-python/tests/', import.meta.url)))
    .filter(name => name.endsWith('.py'))
    .map(name => `server-python/tests/${name}`)
]

test('active project files do not reference the removed legacy backend', async () => {
  const legacy = /Spring[ -]?Boot|springframework|Maven|mvnw|server\/src\/main\/java|JDK 21|PI_JAVA_TOOL_URL|\bJava\b|LangChain4j|Redisson|\bJVM\b/gi
  const matches = []

  for (const relativePath of [...fixedFiles, ...docs, ...backendSource]) {
    const content = await readFile(new URL(relativePath, root), 'utf8')
    const found = content.match(legacy)
    if (found) matches.push(`${relativePath}: ${[...new Set(found)].join(', ')}`)
  }

  assert.deepEqual(matches, [], matches.join('\n'))
})
