import test from 'node:test'
import assert from 'node:assert/strict'
import { request } from '../src/volc.mjs'
import { plan } from '../src/library.mjs'

test('Volcengine context is passed as an addition and keeps old cache entries intact', () => {
  const row = { voice: 'peach', text: '你好，小猫！', id: 'greet' }
  assert.ok(!request(row).req_params.additions)
  assert.deepEqual(
    JSON.parse(request({ ...row, direction: '  轻声说话  ' }).req_params.additions),
    { context_texts: ['轻声说话'] },
  )
  const result = plan(
    [
      row,
      { ...row, id: 'two', direction: '轻声说话' },
      { ...row, id: 'three', direction: '轻声说话' },
    ],
    '/nonexistent',
  )
  assert.equal(result.missing, 2)
  assert.equal(result.characters, 2 * row.text.length)
  assert.throws(() => request({ ...row, direction: '  ' }))
  assert.throws(() => request({ ...row, direction: '说'.repeat(201) }))
  assert.throws(() => request({ ...row, voice: 'tingting', direction: 'hi' }))
})
