import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { createInterface } from 'node:readline'

const { chromium } = createRequire(import.meta.url)('playwright')
const browser = await chromium.launch({
  channel: 'chrome',
  args: [
    '--use-fake-device-for-media-stream',
    '--use-fake-ui-for-media-stream',
    '--use-file-for-fake-audio-capture=' + resolve('audio/yuzu/warm.wav'),
  ],
})
const child = spawn('.venv/bin/python', ['-u', 'test/editor_server.py', '--desk', '--local'], {
  stdio: ['ignore', 'pipe', 'inherit'],
})
try {
  const [url] = await once(createInterface({ input: child.stdout }), 'line')
  const page = await browser.newPage({ viewport: { width: 1320, height: 940 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    if (!r.url().startsWith(url) && !r.url().startsWith('blob:')) errors.push(r.url())
  })
  page.on('dialog', (d) => d.accept())
  page.setDefaultTimeout(15000)
  const click = (s) => page.locator(s).first().click()
  const waitFor = (fn, arg = null) => page.waitForFunction(fn, arg, { timeout: 180000 })
  const json = async (path) => (await page.request.get(url + path)).json()
  const waitDone = async (id) => {
    await waitFor(
      (id) =>
        document.querySelector('#person code')?.textContent === id ||
        document.querySelector('#job.failed'),
      id,
    )
    assert.equal(await page.locator('#job.failed').count(), 0, await page.textContent('#jobText'))
    await page.waitForSelector('#profile')
    return (await json('desk/info')).items.find((p) => p.id === id)
  }
  const post = (path, data) =>
    page.request.post(url + path, { headers: { Origin: url.slice(0, -1) }, data })
  assert.equal((await page.request.post(url + 'desk/characters', { data: {} })).status(), 403)
  assert.equal((await post('desk/cloud', { engine: 'volc', confirm: true })).status(), 400)
  assert.equal(
    (
      await post('desk/characters', {
        kind: 'reference',
        name: 'x',
        id: 'x',
        lang: 'english',
        audio: '/etc/hosts',
      })
    ).status(),
    400,
  )
  assert.equal((await page.request.get(url + 'desk/example/other.wav')).status(), 404)
  await page.goto(url)
  await page.waitForSelector('.voice')
  assert(await page.isHidden('#keys'))
  assert(await page.isHidden('#engine'))
  await click('#agent')
  assert.match(await page.textContent('#commands'), /voice render/)
  await click('#cli [data-close]')
  await click('#modelState')
  await page.waitForSelector('.systemLine')
  const doctor = await json('desk/doctor')
  assert.equal(doctor.loaded, false)
  assert.match(doctor.data, /\/voice-studio-test-[^/]+$/)
  const cli = (...args) =>
    JSON.parse(
      execFileSync('./voice', args, {
        encoding: 'utf8',
        env: { ...process.env, VOICE_STUDIO_HOME: doctor.data },
      }),
    )
  await click('#system [data-close]')
  await click('#dialogue')
  await page.fill('#script', 'yuzu：山谷里有回声吗？\npeach：你听。')
  await page.reload()
  await page.waitForSelector('.voice')
  assert.equal(await page.getAttribute('#dialogue', 'aria-pressed'), 'true')
  assert.match(await page.inputValue('#script'), /山谷里/)
  const dialogue = await page.inputValue('#script')
  cli(
    'add',
    'from-cli',
    '--name',
    '终端人物',
    '--reference',
    'audio/yuzu/warm.wav',
    '--text',
    '小院里的石榴树长出了新叶，小鸟也在树上搭好了窝。',
  )
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
  await page.locator('#voices button').filter({ hasText: '终端人物' }).waitFor()
  assert.equal(await page.inputValue('#script'), dialogue)
  await click('#solo')
  assert.equal(await page.inputValue('#script'), '山谷里有回声吗？\n你听。')
  await click('#dialogue')
  assert.equal(await page.inputValue('#script'), dialogue)
  await click('#newVoice')
  await click('[data-mode="reference"]')
  await page.fill('#personName', '晨音')
  await page.fill('#personId', 'chenyin')
  await page.locator('#recordings').setInputFiles('audio/yuzu/warm.wav')
  await page.waitForSelector('.transcript')
  await page.fill('.transcript', '小院里的石榴树长出了新叶，小鸟也在树上搭好了窝。')
  await click('#submitVoice')
  const ref = await waitDone('chenyin')
  assert.equal(ref.kind, 'reference')
  assert.equal((await page.request.get(url + 'sample/chenyin')).status(), 200)
  await click('#createVoice')
  await click('[data-mode="reference"]')
  await click('#record')
  await waitFor(() => document.querySelector('#record').textContent.includes(' / '))
  await page.waitForTimeout(1600)
  await click('#record')
  await page.waitForSelector('.transcript')
  assert.match(await page.textContent('.filename'), /麦克风/)
  await click('.clip button:last-child')
  await click('[data-mode="trained"]')
  await click('#demoSet')
  await page.waitForSelector('.clip:nth-child(5)')
  await page.locator('#recordings').setInputFiles('audio/yuzu/warm.wav')
  await waitFor(() => document.querySelector('#creatorStatus').textContent.includes('重复录音'))
  assert.equal(await page.locator('.clip').count(), 5)
  const expectedText = await page
    .locator('.transcript')
    .evaluateAll((nodes) => nodes.map((n) => n.value))
  const [setDownload] = await Promise.all([page.waitForEvent('download'), click('#saveDataset')])
  const setPath = resolve(doctor.data, 'training.zip')
  await setDownload.saveAs(setPath)
  assert.equal(
    cli('train', 'zipped', '--name', '打包训练', '--dataset', setPath, '--dry-run').clips.length,
    5,
  )
  await click('#removeClips')
  await page.locator('#recordings').setInputFiles(setPath)
  await page.waitForSelector('.clip:nth-child(5)')
  assert.deepEqual(
    await page.locator('.transcript').evaluateAll((nodes) => nodes.map((n) => n.value)),
    expectedText,
  )
  console.log('duplicate upload rejection, training ZIP download, CLI preflight and web restore OK')
  await page.fill('#personId', 'cancel-demo')
  await page.fill('#epochs', '12')
  await click('#submitVoice')
  await click('#cancelJob')
  await waitFor(() => /已取消|失败/.test(document.querySelector('#jobText').textContent))
  assert.equal((await json('desk/job')).status, 'cancelled')
  assert(!(await json('desk/info')).voices['cancel-demo'])
  console.log('local-only routes, browser draft, reference import, synthetic mic, cancellation OK')
  await click('#createVoice')
  await page.fill('#personId', 'yuzu-demo')
  await page.fill('#epochs', '3')
  await click('#submitVoice')
  await page.waitForSelector('#cancelJob')
  await page.reload()
  await waitFor(
    () =>
      document.querySelector('#jobText').textContent.includes('已保存') ||
      document.querySelector('#job.failed'),
  )
  assert.equal((await json('desk/job')).status, 'done', await page.textContent('#jobText'))
  await click('#showJob')
  const trained = await waitDone('yuzu-demo')
  assert.equal(trained.training.parameters, 2048)
  assert.equal(trained.training.clips.length, 5)
  assert.equal(trained.training.clips.at(-1).role, 'validation')
  const source = cli(
    'train',
    'verify-demo',
    '--name',
    '预检',
    '--dry-run',
    '--dataset',
    'audio/yuzu/manifest.json',
  )
  assert.deepEqual(trained.training.clips, source.clips)
  await page.fill('#tryText', '好久不见，今天过得怎么样？')
  await click('#tryVoice')
  await waitFor(
    () =>
      document.querySelectorAll('.compareRow audio').length === 2 ||
      !document.querySelector('#tryVoice').disabled,
  )
  const takes = await page.locator('.compareRow audio').evaluateAll((es) => es.map((e) => e.src))
  assert.equal(takes.length, 2, await page.textContent('#tryStatus'))
  assert.notEqual(takes[0], takes[1])
  const clips = await Promise.all(takes.map(async (src) => (await page.request.get(src)).body()))
  assert(!clips[0].equals(clips[1]))
  assert.equal(clips[0].subarray(0, 4).toString(), 'RIFF')
  console.log(
    'real speaker training, task recovery, comparison OK',
    trained.training.before,
    trained.training.after,
  )
  const [download] = await Promise.all([page.waitForEvent('download'), click('#pack')])
  assert.equal(download.suggestedFilename(), 'yuzu-demo.zip')
  await click('#openBundle')
  await page.locator('#bundleFile').setInputFiles(await download.path())
  await click('#bundleForm [type=submit]')
  await waitFor(() => document.querySelector('#bundleError').textContent.includes('已存在'))
  await page.fill('#bundleId', 'restored')
  await page.fill('#bundleName', '导入人物')
  await click('#bundleForm [type=submit]')
  await waitFor(() => document.querySelector('#person code')?.textContent === 'restored')
  assert.equal(
    (await json('desk/info')).items.find((item) => item.id === 'restored').training.sha256,
    trained.training.sha256,
  )
  await page.locator('.choose').filter({ hasText: 'yuzu-demo' }).click()
  console.log('profile download, duplicate rejection and reimport OK')
  await click('#usePerson')
  await page.waitForSelector('#workbench')
  assert.match(await page.textContent('#voices [aria-pressed=true]'), /小柚试练/)
  await click('#dialogue')
  await page.fill('#script', 'yuzu-demo：好久不见，今天过得怎么样？\nchenyin：我很喜欢晴天。')
  await click('#advanced summary')
  await page.fill('#seed', '42')
  await page.selectOption('#mood', 'natural')
  await click('#make')
  await waitFor(() => document.querySelector('.record') || document.querySelector('#status.error'))
  assert.equal(await page.locator('#status.error').count(), 0, await page.textContent('#status'))
  const record = (await json('desk/info')).history[0]
  const project = await json('video/' + record.id + '/project.json')
  assert.deepEqual(
    project.lines.map((l) => l.voice),
    ['yuzu-demo', 'chenyin'],
  )
  assert.equal(project.lines[0].take + '.wav', takes[1].split('/').pop())
  assert.match(await page.getAttribute('#editTake', 'href'), new RegExp(record.id))
  const latest = cli('history', '--limit', '1').projects[0]
  assert.equal(latest.id, record.id)
  assert.equal(cli('plan', '--project', latest.project).stats.cached, 2)
  const [editor] = await Promise.all([page.waitForEvent('popup'), click('#editTake')])
  editor.on('pageerror', (e) => errors.push(e.message))
  editor.on('dialog', (d) => d.accept())
  await editor.waitForSelector('#master')
  assert.equal(await editor.locator('select.voice').first().inputValue(), 'yuzu-demo')
  assert.equal(await editor.locator('select.reference:visible').count(), 1)
  await editor.locator('select.reference').first().selectOption('original')
  await editor.locator('#make').click()
  await editor.waitForFunction(
    (id) =>
      !document.querySelector('#master').hidden &&
      !document.querySelector('#json').href.includes(id),
    record.id,
  )
  const edited = await (
    await page.request.get(await editor.locator('#json').evaluate((a) => a.href))
  ).json()
  assert.equal(edited.lines[0].referenceOnly, true)
  assert.equal(edited.lines[0].take + '.wav', takes[0].split('/').pop())
  await editor.close()
  console.log('CLI sync, dialogue mode, editor deep link and trained/reference switch OK')
  await click('#modelState')
  await click('#release')
  await waitFor(() => document.querySelector('#systemStatus').textContent.includes('已释放'))
  assert.equal((await json('desk/doctor')).loaded, false)
  await click('#system [data-close]')
  await click('#newVoice')
  await click('[data-mode="design"]')
  await page.fill('#personId', 'wanxing')
  await page.fill('#personName', '晚星')
  await page.fill('#designText', '风儿轻轻吹过了山谷。')
  await click('#submitVoice')
  const design = await waitDone('wanxing')
  assert.equal(design.kind, 'design')
  assert.equal(design.design.seed, 42)
  await click('#createVoice')
  await click('[data-mode="trained"]')
  for (const width of [320, 375, 820, 1260]) {
    await page.setViewportSize({ width, height: 800 })
    for (const id of ['#creator', '#library'])
      assert(
        await page.locator(id).evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        id + ' ' + width,
      )
  }
  assert.deepEqual(errors, [])
  console.log('multi-speaker rendering, cache reuse, model release, real voice design, layouts OK')
} finally {
  child.kill('SIGINT')
  await browser.close()
}
