// Offline scratch tracks on macOS. Keep names and exports separate from cloud voices.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
export function localVoice({
  req_params: {
    speaker,
    text,
    audio_params: { speech_rate },
  },
}) {
  if (process.platform !== 'darwin') throw Error('本地朗读需要 macOS')
  const folder = mkdtempSync(join(tmpdir(), 'studio-'))
  try {
    const file = join(folder, 'take.wav')
    const speed = Math.round((speaker === 'Tingting' ? 155 : 150) * (1 + speech_rate / 100))
    execFileSync(
      '/usr/bin/say',
      ['-v', speaker, '-r', String(speed), '-o', file, '--data-format=LEI16@24000', '-f', '-'],
      { input: text }
    )
    return { audio: readFileSync(file) }
  } finally {
    rmSync(folder, { recursive: true, force: true })
  }
}
