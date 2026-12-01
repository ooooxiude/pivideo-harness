import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const script = await readFile(new URL('./dev-up.sh', import.meta.url), 'utf8')

test('FastAPI infrastructure bootstrap has no host Java prerequisite', () => {
  assert.doesNotMatch(script, /java_major|java_version|JDK 21|command in[^\n]*java/)
})
