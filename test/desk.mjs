import { createRequire } from 'node:module'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
const { chromium } = createRequire(import.meta.url)('playwright')
const browser = await chromium.launch({ channel: 'chrome' })
const proc = spawn('.venv/bin/python', ['-u', 'test/editor_server.py', '--desk'], {
  stdio: ['ignore', 'pipe', 'inherit'],
  env: {
    ...process.env,
    VOLC_TTS_API_KEY: '',
    SILICONFLOW_API_KEY: '',
    NODE_OPTIONS: '--import=' + new URL('mock-provider.mjs', import.meta.url).href,
  },
})
try {
  const [url] = await once(createInterface({ input: proc.stdout }), 'line')
  const page = await browser.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    if (!r.url().startsWith(url)) errors.push(r.url())
  })
  let allow = true
  page.on('dialog', (dialog) => (allow ? dialog.accept() : dialog.dismiss()))
  const click = (s) => page.locator(s).first().click()
  const wait = async (n) => {
    await page.waitForFunction(
      (n) =>
        document.querySelectorAll('.record').length === n ||
        document.querySelector('#status.error'),
      n,
      { timeout: 120000 },
    )
    assert.equal(await page.locator('#status.error').count(), 0, await page.textContent('#status'))
  }
  assert.equal((await page.request.post(url + 'desk/cloud', { data: {} })).status(), 403)
  await page.goto(url)
  await page.waitForSelector('.voice')
  await click('#sample')
  await page.waitForFunction(() => document.querySelector('#preview').currentTime > 0)
  await click('#sample')
  await click('#clear')
  assert(await page.isDisabled('#make'))
  await page
    .locator('#file')
    .setInputFiles({
      name: 'example.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from('小柚子，你听！\n窗外的小鸟正在唱歌呢。'),
    })
  await page.selectOption('#mood', 'tender')
  await page.locator('#tempo').press('ArrowRight')
  const firstTake = page.waitForRequest((r) => r.url().endsWith('/video/take'))
  await click('#make')
  await firstTake
  await click('#make')
  await page.waitForFunction(
    () => document.querySelector('#status').textContent.includes('已停止'),
    null,
    { timeout: 120000 },
  )
  await click('#make')
  await wait(1)
  const first = (await (await page.request.get(url + 'desk/info')).json()).history[0]
  const project = await (await page.request.get(url + 'video/' + first.id + '/project.json')).json()
  assert.equal(project.lines.length, 2)
  assert.equal(project.lines[1].mood, 'tender')
  assert.equal(project.lines[0].tempo, 1.05)
  await click('#toggle')
  await page.waitForFunction(() => document.querySelector('#audio').currentTime > 0)
  await click('#toggle')
  await click('#download')
  const [download] = await Promise.all([page.waitForEvent('download'), click('#menu a')])
  assert(download.suggestedFilename().endsWith('.mp3'))
  assert.equal(await download.failure(), null)
  console.log('local synthesis, preset, stop/resume, playback, download OK', first.duration)
  await page.selectOption('#engine', 'silicon')
  await click('#make')
  await page.fill('#volc', 'fake-volc')
  await page.fill('#silicon', 'fake-silicon')
  await click('#configForm .primary')
  allow = false
  await click('#make')
  assert.equal(await page.locator('.record').count(), 1)
  allow = true
  await click('#make')
  await wait(2)
  const cloud = (await (await page.request.get(url + 'desk/info')).json()).history[0]
  assert.equal(cloud.engine, 'silicon')
  const result = await page.request.get(url + 'cloud/' + cloud.id + '/project.json')
  assert(!(await result.text()).includes('fake-silicon'))
  assert.equal((await page.request.get(url + 'cloud/' + cloud.id + '/voice.wav')).status(), 200)
  await page.selectOption('#engine', 'volc')
  await page.fill('#script', '这句校验鉴权错误，不会发到真实服务。')
  await click('#make')
  await page.waitForSelector('#status.error')
  assert.match(await page.textContent('#status'), /鉴权/)
  await page.reload()
  await wait(2)
  await click('.record [title="复用文案与音色"]')
  await page.waitForFunction(() => document.querySelector('#engine').value === 'silicon')
  await click('#make')
  assert(await page.isVisible('#config'))
  assert.equal(await page.inputValue('#silicon'), '')
  await click('#cancel')
  for (const width of [375, 850, 1280]) {
    await page.setViewportSize({ width, height: 810 })
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  }
  assert.deepEqual(errors, [])
  console.log('mock cloud, confirmation, errors, history, key lifetime, layouts OK')
} finally {
  proc.kill('SIGINT')
  await browser.close()
}
