import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { makeCloud } from '../src/cloud.mjs'
const job = {
  text: '你猜，门外是谁？',
  engine: 'volc',
  key: 'test-token',
  voice: 'peach',
  tempo: 1.1,
  mood: 'wonder',
}
const mp3 = Buffer.from('ID3' + 'x'.repeat(300))
test('cloud choices, instructions, credential isolation, and Volc cache', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'desk-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const stub = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.redirect, 'error')
    const body = JSON.parse(options.body)
    if (url.includes('bytedance')) {
      assert.equal(options.headers['X-Api-Key'], 'test-token')
      assert.equal(body.req_params.audio_params.speech_rate, 10)
      assert.match(body.req_params.additions, /好奇/)
      return new Response(
        JSON.stringify({ code: 0, data: mp3.toString('base64') }) + '\n{"code":20000000}',
      )
    }
    assert.equal(url, 'https://api.siliconflow.cn/v1/audio/speech')
    assert.equal(options.headers.Authorization, 'Bearer example')
    assert.equal(body.voice, 'FunAudioLLM/CosyVoice2-0.5B:claire')
    assert.equal(body.input, job.text)
    assert.equal(body.speed, 1.1)
    return new Response(mp3)
  })
  assert.deepEqual(await makeCloud(job, dir), mp3)
  assert.deepEqual(await makeCloud(job, dir), mp3)
  assert.equal(stub.mock.callCount(), 1)
  for (const p of readdirSync(dir)) assert(!readFileSync(join(dir, p)).includes(job.key))
  const cloud = { ...job, engine: 'silicon', voice: 'claire', mood: 'natural', key: 'example' }
  assert.deepEqual(await makeCloud(cloud, dir), mp3)
  for (const changes of [
    { engine: 'other' },
    { text: ' ' },
    { voice: 'peach' },
    { tempo: 3 },
    { key: '' },
    { mood: 'invalid' },
    { text: '句'.repeat(1001) },
  ]) {
    await assert.rejects(makeCloud({ ...cloud, ...changes }, dir), RangeError)
  }
  assert.equal(stub.mock.callCount(), 2)
})
