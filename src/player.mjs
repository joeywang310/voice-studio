import { writeFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import voices from '../voices.json' with { type: 'json' }
export function writePlayer(manifest, dir) {
  const template = readFileSync(new URL('./player.html', import.meta.url), 'utf8')
  const data = JSON.stringify(
    manifest.map(({ id, voice, text, file }) => ({ id, name: voices[voice].name, text, file }))
  ).replaceAll('<', '\\u003c')
  writeFileSync(
    join(dir, 'index.html'),
    template.replace('/*DATA*/[]', () => data)
  )
}
