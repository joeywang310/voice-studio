import { TemporaryError, withRetry, serviceError } from './retry.mjs'
import { randomUUID } from 'node:crypto'
import voices from '../voices.json' with { type: 'json' }

export const resource = 'seed-tts-2.0'
const endpoint = 'https://openspeech.bytedance.com/api/v3/tts/unidirectional'

export function request({ voice, text, rate, direction }) {
  if (!Object.hasOwn(voices, voice)) throw Error('Unknown voice: ' + voice)
  const preset = voices[voice]
  if (typeof text !== 'string' || !text.trim()) throw Error('Text is empty')
  rate ??= preset.rate
  if (!Number.isInteger(rate) || rate < -50 || rate > 100) throw Error('Invalid speech rate')
  if (
    direction != null &&
    (preset.local ||
      typeof direction !== 'string' ||
      !direction.trim() ||
      [...direction.trim()].length > 200)
  )
    throw Error('请给豆包 2.0 音色填写 1 至 200 字的朗读指令。')
  return {
    req_params: {
      text: text.trim(),
      speaker: preset.speaker,
      audio_params: {
        ...(preset.local ? { format: 'wav' } : { format: 'mp3', sample_rate: 24000 }),
        speech_rate: rate,
      },
      ...(direction ? { additions: JSON.stringify({ context_texts: [direction.trim()] }) } : {}),
    },
  }
}

export async function synthesize(payload, key = process.env.VOLC_TTS_API_KEY) {
  if (!key) throw Error('请设置 VOLC_TTS_API_KEY 后再生成。')
  return withRetry(() => send(payload, key))
}

async function send(payload, key) {
  const response = await fetch(endpoint, {
    method: 'POST',
    redirect: 'error',
    signal: AbortSignal.timeout(60000),
    body: JSON.stringify({ user: { uid: 'voice-studio' }, ...payload }),
    headers: {
      'Content-Type': 'application/json',
      'X-Api-Key': key,
      'X-Api-Resource-Id': resource,
      'X-Api-Request-Id': randomUUID(),
      'X-Control-Require-Usage-Tokens-Return': '*',
    },
  })
  const raw = await response.text()
  const msg = (value) =>
    String(value || '')
      .replaceAll(key, '[key]')
      .slice(0, 250)
  if (!response.ok) {
    let info
    try {
      const err = JSON.parse(raw)
      info =
        err.message ||
        err.header?.message ||
        err.error?.message ||
        err.error ||
        err.header?.status_text ||
        err.status_text
    } catch {}
    if (!info) info = raw.slice(0, 400)
    throw serviceError(
      'HTTP ' + response.status + ' ' + msg(info || response.headers.get('X-Api-Message')),
      response.status,
    )
  }
  const chunks = []
  for (const line of raw.split(/\r?\n/)) {
    if (!line.trim()) continue
    const { code = 0, data, message, usage } = JSON.parse(line)
    if (code === 20000000) {
      const audio = Buffer.concat(chunks)
      if (
        audio.length < 256 ||
        !(
          audio.subarray(0, 3).toString() === 'ID3' ||
          (audio[0] === 255 && (audio[1] & 224) === 224)
        )
      )
        throw Error('Invalid MP3')
      return { audio, usage }
    }
    if (code !== 0) throw serviceError(code + ' ' + msg(message), code)
    if (typeof data === 'string' && data) chunks.push(Buffer.from(data, 'base64'))
  }
  throw new TemporaryError('Incomplete audio stream')
}
