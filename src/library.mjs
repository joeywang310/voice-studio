import { createHash, randomUUID } from 'node:crypto'
import { join, dirname, resolve } from 'node:path'
import { mkdirSync, readFileSync, existsSync, writeFileSync, renameSync, copyFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import voices from '../voices.json' with { type: 'json' }
import { localVoice } from './local.mjs'
import { request, resource, synthesize } from './volc.mjs'
export const root = fileURLToPath(new URL('../', import.meta.url))
const digest = (data) => createHash('sha256').update(data).digest('hex')

function write(path, data) {
  mkdirSync(dirname(path), { recursive: true })
  const tmp = path + '.' + randomUUID() + '.part'
  writeFileSync(tmp, data, { flag: 'wx' })
  renameSync(tmp, path)
}
export function plan(rows, dir = join(root, '.cache')) {
  if (!Array.isArray(rows) || !rows.length) throw Error('Expected a non-empty script array')
  const ids = new Set()
  const pending = new Set()
  let characters = 0
  const items = rows.map((row) => {
    const { id, voice } = row
    const uid = (voice + '/' + id).toLowerCase()
    if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]+$/.test(id) || ids.has(uid))
      throw Error('Invalid or duplicate clip ID: ' + id)
    ids.add(uid)
    const payload = request(row)
    const local = !!voices[voice].local
    const engine = local ? 'macOS-say' : resource
    const hash = digest(JSON.stringify([engine, payload]))
    const audio = join(dir, hash + '.' + payload.req_params.audio_params.format)
    const meta = join(dir, hash + '.json')
    const hit =
      existsSync(audio) &&
      existsSync(meta) &&
      digest(readFileSync(audio)) === JSON.parse(readFileSync(meta, 'utf8')).sha256
    if (!hit && !pending.has(hash)) {
      pending.add(hash)
      if (!local) characters += [...payload.req_params.text].length
    }
    return { id, voice, payload, hash, audio, meta, hit, local, engine }
  })
  return { items, characters, missing: pending.size }
}
export async function generate(batch, { maxChars = 0, report = () => {}, tts = synthesize } = {}) {
  if (!Number.isSafeInteger(maxChars) || batch.characters > maxChars)
    throw Error('待生成字符超过本次上限 ' + maxChars)
  const made = new Set()
  let used = 0
  for (const job of batch.items) {
    if (job.hit || made.has(job.hash)) continue
    if (!job.local && used + [...job.payload.req_params.text].length > maxChars)
      throw Error('到达本次字符上限')
    const { audio, usage } = job.local ? localVoice(job.payload) : await tts(job.payload)
    const meta = {
      resource: job.engine,
      ...job.payload,
      usage,
      sha256: digest(audio),
      created: new Date().toISOString(),
    }
    write(job.audio, audio)
    write(job.meta, JSON.stringify(meta, null, 2) + '\n')
    made.add(job.hash)
    if (!job.local)
      used += Number.isFinite(usage?.text_words)
        ? usage.text_words
        : [...job.payload.req_params.text].length
    report({ id: job.id, voice: job.voice, bytes: audio.length, usage, count: made.size, used })
  }
  return used
}
export function exportClips(rows, destination, dir) {
  const batch = plan(rows, dir)
  if (batch.missing) throw Error('离线库缺少 ' + batch.missing + ' 条，请先生成。')
  const manifest = batch.items.map(({ id, voice, payload, hash, audio, meta }) => {
    const file = voice + '/' + id + '.' + payload.req_params.audio_params.format
    const output = resolve(destination, file)
    mkdirSync(dirname(output), { recursive: true })
    copyFileSync(audio, output)
    return {
      id,
      voice,
      file,
      hash,
      ...payload.req_params,
      sha256: JSON.parse(readFileSync(meta, 'utf8')).sha256,
    }
  })
  write(join(destination, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n')
  return manifest
}
