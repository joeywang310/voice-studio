import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { generate, plan } from './library.mjs'
import { synthesize } from './volc.mjs'
import { withRetry, serviceError } from './retry.mjs'

const directions = {
  natural: '',
  tender: '温柔、亲切地讲述，句末轻轻收住',
  wonder: '带着好奇心提问，语气轻快',
  spark: '用惊喜、兴奋的语气讲述',
  hush: '放低声音，轻轻地说悄悄话',
}
const model = 'FunAudioLLM/CosyVoice2-0.5B'
const siliconVoices = ['claire', 'diana', 'bella', 'alex']

async function silicon({ text, voice, tempo, key }) {
  const res = await fetch('https://api.siliconflow.cn/v1/audio/speech', {
    method: 'POST',
    redirect: 'error',
    signal: AbortSignal.timeout(60000),
    headers: { Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model,
      input: text,
      voice: model + ':' + voice,
      speed: tempo,
      response_format: 'mp3',
    }),
  })
  if (!res.ok) throw serviceError('HTTP ' + res.status, res.status)
  const data = Buffer.from(await res.arrayBuffer())
  if (
    data.length < 256 ||
    !(data.subarray(0, 3).toString() === 'ID3' || (data[0] === 255 && (data[1] & 224) === 224))
  )
    throw Error('Invalid MP3')
  return data
}

export async function makeCloud(job, dir) {
  const { engine, voice, text, tempo, mood, key } = job
  const voices = engine === 'silicon' ? siliconVoices : ['peach', 'dacey']
  if (
    !['silicon', 'volc'].includes(engine) ||
    !voices.includes(voice) ||
    typeof text !== 'string' ||
    !text.trim() ||
    [...text].length > 1000 ||
    typeof key !== 'string' ||
    !key.trim() ||
    typeof mood !== 'string' ||
    !Object.hasOwn(directions, mood) ||
    (engine === 'silicon' && mood !== 'natural') ||
    !Number.isFinite(tempo) ||
    tempo < 0.8 ||
    tempo > 1.2
  )
    throw new RangeError('Invalid settings')
  if (engine === 'silicon') return withRetry(() => silicon(job))
  const row = {
    id: 'studio',
    voice,
    text,
    rate: Math.round((tempo - 1) * 100),
    direction: directions[mood] || undefined,
  }
  const batch = plan([row], dir)
  await generate(batch, { maxChars: 1000, tts: (payload) => synthesize(payload, key) })
  return readFileSync(batch.items[0].audio)
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    process.stdout.write(await makeCloud(JSON.parse(readFileSync(0, 'utf8'))))
  } catch (err) {
    // Don't propagate vendor responses, credentials or script contents.
    process.exitCode =
      err instanceof RangeError
        ? 2
        : /401|403|unauthorized|not granted|权限|未授权/i.test(err.message)
          ? 3
          : /402|429|quota|balance|额度|欠费/i.test(err.message)
            ? 4
            : 5
  }
}
