import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import path from 'node:path'

// Creates a fresh SYNTHETIC fixture set (random suffix) in the local development database
// through the owner-role CLI. Output (random passwords, pre-enrolled TOTP secrets for the
// synthetic staff accounts) is written to the gitignored .run/ directory with mode 600.
export const FIXTURES = path.resolve(import.meta.dirname, '../../.run/e2e-fixtures.json')

export default function globalSetup() {
  const backend = path.resolve(import.meta.dirname, '../../backend')
  mkdirSync(path.dirname(FIXTURES), { recursive: true })
  execFileSync(path.join(backend, '.venv/bin/python'), ['-m', 'app.cli', 'seed-e2e', '--out', FIXTURES], {
    cwd: backend,
    stdio: ['ignore', 'ignore', 'inherit'],
  })
}
