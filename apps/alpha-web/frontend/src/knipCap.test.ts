// Unused frontend files and dependencies, found by the installed knip binary with the
// options of the `knip` script in package.json. Every hit that existed when the check came in
// is named in knip.json (ignoreFiles, ignoreDependencies); with config hints as errors an
// entry that no longer matches fails the run, so those lists only shrink.
// The rule: docs/reference/invariants/web-frontend-build.md (Unused frontend files (knip)).

import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, describe, expect, it } from 'vitest'

const FRONTEND = fileURLToPath(new URL('..', import.meta.url))
const KNIP = join(FRONTEND, 'node_modules', '.bin', 'knip')
const TIMEOUT_MS = 120_000

interface KnipConfig {
  entry: string[]
  ignoreFiles?: string[]
  ignoreDependencies?: string[]
  [key: string]: unknown
}

const packageJson = JSON.parse(readFileSync(join(FRONTEND, 'package.json'), 'utf8')) as {
  scripts: Record<string, string>
}
const config = JSON.parse(readFileSync(join(FRONTEND, 'knip.json'), 'utf8')) as KnipConfig
// The script's own options, so the test and `npm run knip` cannot drift apart.
const [scriptBin, ...SCRIPT_ARGS] = packageJson.scripts.knip.split(' ')

// Outside the repository, so no fixture is part of the real tree.
const scratch = mkdtempSync(join(tmpdir(), 'knip-cap-'))
afterAll(() => rmSync(scratch, { recursive: true, force: true }))

function knip(cwd: string, args: string[]): { status: number | null; output: string } {
  const run = spawnSync(KNIP, [...args, '--no-progress'], { cwd, encoding: 'utf8' })
  expect(run.error).toBeUndefined()
  return { status: run.status, output: `${run.stdout}\n${run.stderr}` }
}

function writeConfig(dir: string, body: KnipConfig): string {
  const path = join(dir, 'knip.json')
  writeFileSync(path, JSON.stringify(body, null, 2))
  return path
}

// A tiny project with the real config minus its ignore lists: an entry that imports one
// module, and a second module nobody imports.
function writeFixtureProject(): { project: string; orphan: string } {
  const project = mkdtempSync(join(scratch, 'project-'))
  const bare: KnipConfig = { ...config }
  delete bare.ignoreFiles
  delete bare.ignoreDependencies
  writeConfig(project, bare)
  writeFileSync(
    join(project, 'package.json'),
    JSON.stringify({ name: 'knip-fixture', private: true, type: 'module' }),
  )
  writeFileSync(
    join(project, 'tsconfig.json'),
    JSON.stringify({ compilerOptions: { module: 'esnext', moduleResolution: 'bundler', strict: true } }),
  )
  // The first entry pattern of the real config names the fixture's entry file.
  expect(config.entry.length).toBeGreaterThan(0)
  writeFileSync(join(project, config.entry[0]), "import { kept } from './kept'\n\nexport const value = kept\n")
  writeFileSync(join(project, 'kept.ts'), 'export const kept = 1\n')
  const orphan = join(project, 'orphan.ts')
  writeFileSync(orphan, 'export const orphan = 2\n')
  return { project, orphan }
}

describe('frontend unused files and dependencies (knip)', () => {
  it('runs the script with files and dependencies, config hints as errors', () => {
    expect(scriptBin).toBe('knip')
    expect(SCRIPT_ARGS).toEqual(['--include', 'files,dependencies', '--treat-config-hints-as-errors'])
  })

  it('keeps each recorded hit sorted, by name', () => {
    for (const list of [config.ignoreFiles ?? [], config.ignoreDependencies ?? []]) {
      expect(list).toEqual([...list].sort())
      for (const name of list) expect(name).not.toMatch(/[*?{}[\]]/)
    }
  })

  it(
    'passes the real tree with the script options',
    () => {
      const { status, output } = knip(FRONTEND, SCRIPT_ARGS)
      expect(output).not.toMatch(/Unused files|Unused (dev)?[dD]ependencies|Configuration hints/)
      expect(status).toBe(0)
    },
    TIMEOUT_MS,
  )

  it(
    'fails on a new unused file and passes once it is deleted',
    () => {
      const { project, orphan } = writeFixtureProject()

      const red = knip(project, ['--include', 'files'])
      expect(red.output).toContain('orphan.ts')
      expect(red.output).not.toContain('kept.ts')
      expect(red.status).not.toBe(0)

      rmSync(orphan)
      const green = knip(project, ['--include', 'files'])
      expect(green.output).not.toContain('orphan.ts')
      expect(green.status).toBe(0)
    },
    TIMEOUT_MS,
  )

  it(
    'fails on an ignoreFiles entry that matches no file',
    () => {
      const dir = mkdtempSync(join(scratch, 'stale-'))
      const control = writeConfig(mkdtempSync(join(dir, 'control-')), config)
      expect(knip(FRONTEND, [...SCRIPT_ARGS, '--config', control]).status).toBe(0)

      const missing = 'src/knipStaleProbeDoesNotExist.ts'
      const stale = writeConfig(mkdtempSync(join(dir, 'stale-')), {
        ...config,
        ignoreFiles: [...(config.ignoreFiles ?? []), missing].sort(),
      })
      const run = knip(FRONTEND, [...SCRIPT_ARGS, '--config', stale])
      // The reporter truncates the hint's identifier column to the terminal width, so the
      // probe's name may print as `….ts`; the control run above is the same config minus
      // the probe, so this hint can only come from the made-up entry.
      expect(run.output).toContain('Configuration hints (1)')
      expect(run.output).toMatch(/ignoreFiles \(no matches\)/)
      expect(run.status).not.toBe(0)
    },
    TIMEOUT_MS,
  )
})
