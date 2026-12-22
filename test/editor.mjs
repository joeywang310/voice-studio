import { createRequire } from 'node:module'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
const { chromium } = createRequire(import.meta.url)('playwright')
const browser = await chromium.launch({ channel: 'chrome' })
const proc = spawn('.venv/bin/python', ['-u', 'test/editor_server.py'], {
  stdio: ['ignore', 'pipe', 'inherit'],
})
try {
  const [url] = await once(createInterface({ input: proc.stdout }), 'line')
  const origin = new URL(url).origin
  const p = await browser.newPage({ viewport: { width: 1280, height: 880 } })
  const errors = []
  p.on('pageerror', (e) => errors.push(e.message))
  p.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  p.on('request', (r) => {
    if (!r.url().startsWith(origin) && !r.url().startsWith('blob:')) errors.push(r.url())
  })
  p.on('dialog', (d) => d.accept())
  p.setDefaultTimeout(15000)
  await p.goto(url)
  const click = async (s) => p.locator(s).first().click()
  const play = async (s) => {
    await click(s)
    await p.waitForFunction(
      () =>
        document.querySelector('#sound').currentTime > 0.02 &&
        !document.querySelector('#sound').paused,
    )
    await click(s)
    await p.waitForFunction(() => document.querySelector('#sound').paused)
  }
  const waitForExport = async () => {
    await p.waitForFunction(
      () =>
        document.querySelector('#status').textContent.includes('已导出到') ||
        document.querySelector('#status').classList.contains('error'),
      null,
      { timeout: 180000 },
    )
    assert.ok(!(await p.locator('#master').isHidden()), await p.locator('#status').textContent())
    return (await p.request.get(await p.locator('#json').evaluate((el) => el.href))).json()
  }
  await click('#new')
  await p.fill('#newName', '本机验证')
  await p.fill(
    '#script',
    '你猜，夜空中最亮的星星在哪里呢？\n快看，云后面露出了一道光！\n晚安，明天见。',
  )
  await click('button[type=submit]')
  await p.waitForSelector('article')
  assert.equal(await p.locator('article').count(), 3)
  assert.deepEqual(await p.locator('.mood').evaluateAll((a) => a.map((x) => x.value)), [
    'wonder',
    'spark',
    'tender',
  ])
  await click('#make')
  await click('#halt')
  await p.waitForFunction(
    () => document.querySelector('#status').textContent.includes('已暂停'),
    null,
    { timeout: 120000 },
  )
  assert.equal(await p.locator('.state').first().textContent(), '已配音')
  await click('#make')
  const a = await waitForExport()
  console.log('real generation, pause and resume OK', a.duration)
  await play('#allPlay')
  await play('.listen')
  await p.locator('.words').nth(1).fill('快看，最亮的那颗星星出现啦！')
  assert.equal(await p.locator('.pending').count(), 1)
  await click('#make')
  const b = await waitForExport()
  assert.equal(a.lines[0].take, b.lines[0].take)
  assert.equal(b.lines[1].text, '快看，最亮的那颗星星出现啦！')
  assert.notEqual(a.lines[1].take, b.lines[1].take)
  assert.equal(a.lines[2].take, b.lines[2].take)
  const before = await p.locator('#srt').evaluate((el) => el.href)
  await p.locator('.silence').first().fill('1450')
  await p.locator('.silence').first().press('Tab')
  assert.equal(await p.locator('.pending').count(), 0)
  await click('#make')
  const c = await waitForExport()
  assert.deepEqual(
    b.lines.map((l) => l.take),
    c.lines.map((l) => l.take),
  )
  assert.equal(c.lines[1].startMs - b.lines[1].startMs, 1000)
  assert.notEqual(await p.locator('#srt').evaluate((el) => el.href), before)
  console.log('take reuse OK, pause shift +1000ms OK')
  await click('.redo')
  await p.waitForFunction(
    () => document.querySelector('#status').textContent.includes('已生成第'),
    null,
    { timeout: 120000 },
  )
  await click('#undo')
  await p.waitForSelector('#master')
  assert.equal(await p.locator('.words').nth(1).inputValue(), b.lines[1].text)
  const [download] = await Promise.all([p.waitForEvent('download'), click('#zip')])
  assert.ok(download.suggestedFilename().endsWith('video.zip'))
  assert.equal(await download.failure(), null)
  await p.locator('#file').setInputFiles({
    name: 'project.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(a)),
  })
  await p.waitForFunction(() => document.querySelector('#status').textContent.includes('已载入'))
  assert.equal(await p.locator('.words').nth(1).inputValue(), a.lines[1].text)
  assert.equal(await p.locator('.pending').count(), 0)
  await click('summary')
  await click('button[data-op=down]')
  assert.equal(await p.locator('.words').nth(0).inputValue(), a.lines[1].text)
  await click('#add')
  assert.equal(await p.locator('article').count(), 4)
  await click('#undo')
  assert.equal(await p.locator('article').count(), 3)
  console.log('download, undo, import, reorder OK')
  await click('.compare')
  await p.waitForFunction(
    () =>
      document.querySelectorAll('article:first-child .versions button').length === 4 &&
      !document.querySelector('#make').disabled,
    null,
    { timeout: 180000 },
  )
  await p.locator('article:first-child .versions button').nth(1).click()
  await p.waitForSelector('article:first-child .versions button:nth-child(2)[aria-pressed=true]')
  await click('#make')
  const chosen = await waitForExport()
  assert.equal(chosen.lines[0].seed, chosen.lines[0].variants[1])
  assert.equal(chosen.precise, true)
  await p.fill('#target', String((chosen.duration + 0.25).toFixed(3)))
  await click('#make')
  const fit = await waitForExport()
  assert.equal(fit.duration, Number((chosen.duration + 0.25).toFixed(3)))
  p.removeAllListeners('dialog')
  p.on('dialog', (d) => d.accept(d.message().includes('ID') ? 'testvoice' : '测试人物'))
  await click('.character')
  await p.waitForSelector('#newVoice option[value=testvoice]', { state: 'attached' })
  await p.reload()
  await p.waitForSelector('article:first-child .versions button:nth-child(2)[aria-pressed=true]')
  assert.equal(Number(await p.inputValue('#target')), fit.duration)
  assert.equal(await p.locator('#newVoice option[value=testvoice]').count(), 1)
  console.log('candidate selection, timing, character creation and reload OK')
  await p.fill('#target', '')
  await click('summary')
  await click('button[data-op=pronounce]')
  await p.locator('.spoken').first().fill('二零二六年的第一束光。')
  await p.locator('.words').first().fill('2026 年的第一束光。')
  await click('#make')
  const reading = await waitForExport()
  assert.equal(reading.lines[0].spokenText, '二零二六年的第一束光。')
  assert.equal(reading.lines[0].text, '2026 年的第一束光。')
  const srt = await p.request.get(await p.locator('#srt').evaluate((el) => el.href))
  assert.match(await srt.text(), /2026 年的第一束光。/)
  await p.reload()
  await p.waitForSelector('.spoken')
  assert.equal(await p.locator('.spoken').first().inputValue(), '二零二六年的第一束光。')
  await p.locator('.words').first().fill('2026年的第一束光。')
  assert.equal(await p.locator('.pending').count(), 0)
  await click('#make')
  const changed = await waitForExport()
  assert.equal(changed.lines[0].take, reading.lines[0].take)
  await click('.clearReading')
  assert.equal(await p.locator('.pending').count(), 1)
  await click('#undo')
  await p.waitForSelector('#master')
  console.log('independent reading, subtitles, cached correction and undo OK')
  await p.goto(origin)
  await p.selectOption('#mood', 'tender')
  await p.fill('#text', '月亮睡着了，小熊也睡着了。')
  await click('#create')
  await p.waitForSelector('.result:not([hidden])', { timeout: 120000 })
  const wav = await p.request.get(await p.locator('#out').evaluate((el) => el.src))
  assert.equal((await wav.body()).subarray(0, 4).toString(), 'RIFF')
  await click('[data-voice=dacey]')
  assert.ok(await p.locator('#moods').isHidden())
  await p.fill('#text', 'Do you see the little bear?')
  await click('#create')
  await p.waitForFunction(() => document.querySelector('#out').src.includes('dacey-'), null, {
    timeout: 120000,
  })
  assert.deepEqual(errors, [])
  console.log('single-line Mandarin with adapter, English without, no external page requests OK')
} finally {
  proc.kill('SIGINT')
  await browser.close()
}
