import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { plan, generate, exportClips } from '../src/library.mjs'
import { serviceError, withRetry, TemporaryError } from '../src/retry.mjs'
import { request, synthesize } from '../src/volc.mjs'
import samples from '../examples/try.json' with { type: 'json' }

test('retry every ten seconds and stop after two retries', async () => {
  const delays = []
  let attempts = 0
  const opts = { sleep: async (ms) => delays.push(ms), log: () => {} }
  await assert.rejects(
    withRetry(() => {
      attempts++
      throw serviceError('busy', 429)
    }, opts),
    TemporaryError
  )
  assert.deepEqual(delays, [10000, 10000])
  assert.equal(attempts, 3)
  for (const problem of [
    serviceError('server unavailable', 503),
    serviceError('timeout', 408),
    new DOMException('timed out', 'TimeoutError'),
    new TypeError('fetch failed', { cause: Error('network') }),
  ]) {
    let n = 0
    assert.equal(
      await withRetry(() => {
        if (!n++) throw problem
        return 'ok'
      }, opts),
      'ok'
    )
    assert.equal(n, 2)
  }
  for (const problem of [
    serviceError('permission denied', 403),
    serviceError('quota exhausted', 429),
    serviceError('bad request', 400),
  ]) {
    let n = 0
    await assert.rejects(
      withRetry(() => {
        n++
        throw problem
      }, opts)
    )
    assert.equal(n, 1)
  }
})

test('deduplicate by settings, resume, verify cache and reject unsafe paths', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'studio-test-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const rows = [samples[0], { ...samples[0], id: 'same' }, { ...samples[0], id: 'slow', rate: -12 }]
  const batch = plan(rows, dir)
  assert.equal(batch.missing, 2)
  assert.equal(batch.characters, 12)
  assert.throws(() => plan([{ ...rows[0], id: '../other' }], dir))
  assert.throws(() => plan([...rows, rows[0]], dir))
  assert.throws(() => plan([{ ...rows[0], voice: 'unknown' }], dir))
  await assert.rejects(generate(batch, { maxChars: 11 }), /上限/)
  let calls = 0
  const tts = async () => {
    if (++calls === 2) throw Error('interrupted')
    return { audio: Buffer.from('test') }
  }
  await assert.rejects(generate(batch, { maxChars: 12, tts }), /interrupted/)
  assert.throws(() => exportClips(rows, join(dir, 'pack'), dir), /缺少/)
  const rest = plan(rows, dir)
  assert.equal(rest.missing, 1)
  await generate(rest, { maxChars: 6, tts })
  assert.equal(calls, 3)
  const out = exportClips(rows, join(dir, 'pack'), dir)
  assert.equal(out.length, 3)
  assert.equal(readFileSync(join(dir, 'pack', out[1].file), 'utf8'), 'test')
  writeFileSync(batch.items[0].audio, 'broken')
  assert.equal(plan(rows, dir).missing, 1)
})
test('provider returns expected MP3 and usage; permission errors redact key', async (t) => {
  const stub = t.mock.method(globalThis, 'fetch', async (_url, options) => {
    assert.equal(options.headers['X-Api-Resource-Id'], 'seed-tts-2.0')
    assert.equal(JSON.parse(options.body).req_params.speaker, 'en_female_dacey_uranus_bigtts')
    const data = Buffer.from('ID3' + 'x'.repeat(300)).toString('base64')
    return new Response(
      JSON.stringify({ code: 0, data }) +
        '\n' +
        JSON.stringify({ code: 20000000, usage: { text_words: 13 } })
    )
  })
  const { audio, usage } = await synthesize(request(samples[1]), 'example-secret')
  assert.equal(audio.length, 303)
  assert.equal(usage.text_words, 13)
  stub.mock.mockImplementation(
    async () => new Response(JSON.stringify({ message: 'example-secret denied' }), { status: 403 })
  )
  await assert.rejects(synthesize(request(samples[0]), 'example-secret'), /403 \[key\] denied/)
  assert.equal(stub.mock.calls.length, 2)
})
