import { readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { generate, plan, exportClips } from './src/library.mjs'
import { writePlayer } from './src/player.mjs'

async function main() {
  const [command = 'plan', file = 'examples/try.json', destination = 'audio/try', cap] =
    process.argv.slice(2)
  if (!['plan', 'generate', 'export', 'listen'].includes(command))
    throw Error('命令示例：node cli.mjs plan examples/try.json')
  const rows = JSON.parse(readFileSync(resolve(file), 'utf8'))
  const batch = plan(rows)
  console.log(
    '共 %d 条，待合成 %d 条，预计云端新增 %d 字符。',
    rows.length,
    batch.missing,
    batch.characters
  )
  if (command === 'plan') return
  if (command === 'generate') {
    const used = await generate(batch, {
      maxChars: Number(cap ?? 0),
      report: ({ id, voice, count, used }) => {
        if (batch.missing < 20 || count % 10 === 0 || count === 1 || count === batch.missing)
          console.log(count + '/' + batch.missing, voice, id, used + ' 字符')
      },
    })
    console.log('本次云端新增 ' + used + ' 字符（接口未返回用量时按文本估算）。')
  }
  const dir = resolve(destination)
  const manifest = exportClips(rows, dir)
  writePlayer(manifest, dir)
  console.log(join(dir, 'index.html'))
  if (command === 'listen') {
    const { execFileSync } = await import('node:child_process')
    if (process.platform === 'darwin') execFileSync('open', [join(dir, 'index.html')])
  }
}
main().catch((err) => {
  console.error(err.message, err.cause?.code ?? '')
  process.exitCode = 1
})
