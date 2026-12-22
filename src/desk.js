import { $, icon, avatar, command, node, notify, request, voices } from './studio-ui.js'
import { initLibrary } from './characters.js'
import { playback, time, url } from './playback.js'

const engines = {
  local: ['Qwen3-TTS'],
  volc: ['豆包语音 2.0', 'peach', 'dacey'],
  silicon: ['CosyVoice2', 'claire', 'diana', 'bella', 'alex'],
}
const moods = {
  auto: '自动识别',
  natural: '自然',
  tender: '温柔',
  wonder: '好奇',
  spark: '惊喜',
  hush: '悄悄话',
}
const examples = [
  '傍晚六点，最后一班开往山里的列车，缓缓驶出了车站。\n\n窗外的城市渐渐远去，山顶被夕阳染成了橘红色。\n\n你有多久，没这样慢慢地看过风景了？',
  '嘘，听！是谁在月光下敲门？\n小兔子踮起脚尖，轻轻地推开了门。\n哇！原来是一群提着小灯笼的萤火虫！',
  '有些故事，从一片落叶开始。\n\n它顺着小溪漂流，穿过森林和田野，终于在一个清晨，第一次见到了大海。',
  'Just before sunset, the last train pulled away from the station.\n\nOutside the window, the distant hills slowly turned to gold.',
  'yuzu：你听见了吗？\npeach：是风吹过了树梢。\nyuzu：我们也去山顶看看吧！',
]
const preview = $('preview'),
  script = $('script'),
  engine = $('engine'),
  mood = $('mood'),
  tempo = $('tempo'),
  gap = $('gap')
const credentials = { volc: '', silicon: '' }
const local = () => engine.value === 'local'
const len = (s) => [...s].length
const max = () => (local() ? 6000 : 1000)
const profile = (id) => info.items.find((p) => p.id === id)
const label = (id) => profile(id)?.name || voices[id]?.[0] || id
const english = (id) => info.english.includes(id)
const available = () => local() || credentials[engine.value] || info.keys[engine.value]
const stopAudio = () => {
  preview.pause()
  player.stop()
}
let voice = 'yuzu',
  info = { history: [], items: [], keys: {}, samples: [], english: [] }
let busy = false,
  stopped = false,
  exampleIndex = 0,
  resume = null,
  dialogue = false,
  ready = false
let previousDialogue = null
const player = playback({
  history: () => info.history,
  label,
  engines,
  restore,
  stopPreview: () => preview.pause(),
  busy: () => busy,
  notify,
})
const library = initLibrary({
  getInfo: () => info,
  refresh,
  use: useVoice,
  stopAudio,
  canRun: () => !busy && !library.running(),
  updateBusy: refreshCount,
})

function refreshCount() {
  const n = len(script.value)
  $('count').textContent = n + ' / ' + max()
  $('count').classList.toggle('over', n > max())
  const content = dialogue
    ? script.value.replace(/^[a-z][a-z0-9_-]*\s*[：:]\s*/gm, '')
    : script.value
  const words = (content.match(/[A-Za-z]+/g) || []).length
  const duration = Math.ceil(
    (len(content.replace(/[A-Za-z\s]/g, '')) / 5.4 + words / 2.5) / (tempo.value / 100),
  )
  $('estimate').innerHTML = duration ? icon('clock') + '预计 ' + time(duration) : ''
  if (!busy)
    $('make').disabled =
      !ready || !script.value.trim() || n > max() || (local() && (!info.local || library.running()))
}
function ranges() {
  for (const el of [tempo, gap]) {
    el.style.setProperty('--pct', (100 * (el.value - el.min)) / (el.max - el.min) + '%')
    el.nextElementSibling.value =
      el === tempo
        ? Number(el.value / 100)
            .toFixed(2)
            .replace(/(\.\d)0$/, '$1') + '×'
        : Number(el.value / 1000) + ' s'
  }
  refreshCount()
}

function status(text, error = false) {
  $('status').hidden = !text
  $('status').textContent = text
  $('status').classList.toggle('error', error)
  $('retryNatural').hidden = !(error && $('target').value && /目标过/.test(text))
}

function jobSettings() {
  return {
    text: script.value.trim(),
    voice,
    engine: engine.value,
    mood: mood.value,
    tempo: tempo.value / 100,
    pause: Number(gap.value),
    dialogue,
    precise: $('precise').checked,
    target: $('target').value ? Number($('target').value) : null,
    seed: $('seed').value ? Number($('seed').value) : null,
    referenceOnly: !$('referenceField').hidden && $('referenceOnly').checked,
  }
}
function remember() {
  if (!ready || !local()) return
  try {
    sessionStorage.setItem(
      'voice.draft',
      JSON.stringify({ ...jobSettings(), text: script.value, resume, previousDialogue }),
    )
    $('draftState').textContent = '本页已暂存'
  } catch {
    $('draftState').textContent = '暂存不可用'
  }
}
function loadDraft() {
  try {
    const raw = sessionStorage.getItem('voice.draft')
    if (!raw) return false
    const data = JSON.parse(raw)
    if (!profile(data.voice) || typeof data.text !== 'string') return false
    voice = data.voice
    dialogue = !!data.dialogue
    script.value = data.text
    tempo.value = data.tempo * 100
    gap.value = data.pause
    $('precise').checked = data.precise
    $('seed').value = data.seed ?? ''
    $('target').value = data.target ?? ''
    $('referenceOnly').checked = data.referenceOnly
    resume = data.resume
    previousDialogue = data.previousDialogue
    changeVoice(voice)
    if (moods[data.mood]) mood.value = data.mood
    $('draftState').textContent = '已恢复暂存'
    return true
  } catch {
    return false
  }
}

function revealVoice() {
  const grid = $('voices')
  const selected = grid.querySelector('[aria-pressed=true]')
  if (!selected || grid.scrollHeight <= grid.clientHeight) return
  const box = grid.getBoundingClientRect()
  const pick = selected.getBoundingClientRect()
  if (pick.top < box.top) grid.scrollTop += pick.top - box.top
  else if (pick.bottom > box.bottom) grid.scrollTop += pick.bottom - box.bottom
}

function changeVoice(next) {
  preview.pause()
  if (!busy) status('')
  if (!dialogue && english(next) && examples.slice(0, 3).includes(script.value))
    script.value = examples[3]
  if (!dialogue && english(voice) && !english(next) && script.value === examples[3])
    script.value = examples[exampleIndex]
  if (next !== voice) $('referenceOnly').checked = false
  voice = next
  const names = engines[engine.value].slice(1)
  $('voices').replaceChildren(
    ...names.map((id) => {
      const b = node('button', 'voice')
      b.setAttribute('aria-pressed', id === voice)
      const hint = dialogue
        ? id
        : local()
          ? (english(id) ? '英语' : '中文') +
            ' · ' +
            ({ trained: '训练', reference: '参考', design: '设计' }[profile(id)?.kind] ||
              (id === 'yuzu' ? '原创' : '模拟'))
          : engine.value === 'volc' && id === 'peach'
            ? '中文 · 原声'
            : voices[id]?.[1]
      b.innerHTML = avatar(id) + icon('check', 'badge')
      b.append(node('span', '', label(id)), node('small', '', hint))
      b.title = label(id) + ' · ' + id
      b.disabled = busy
      b.onclick = () => {
        changeVoice(id)
        if (dialogue) {
          const prior = script.value.slice(0, script.selectionStart)
          const prefix = prior && !prior.endsWith('\n') ? '\n' : ''
          script.setRangeText(prefix + id + '：', script.selectionStart, script.selectionEnd, 'end')
          script.focus()
        } else $('voices').children[names.indexOf(id)].focus({ preventScroll: true })
        refreshCount()
        remember()
      }
      return b
    }),
  )
  const prev = mood.value
  mood.replaceChildren(
    ...Object.entries(moods)
      .filter(([k]) => local() || k !== 'auto')
      .map(([k, v]) => new Option(v, k)),
  )
  mood.value =
    engine.value === 'silicon'
      ? 'natural'
      : Array.from(mood.options).some((o) => o.value === prev)
        ? prev
        : local()
          ? 'auto'
          : 'natural'
  $('typeIcon').setAttribute('href', local() ? '#cpu' : '#cloud')
  $('sample').hidden = local() ? !info.samples.includes(voice) : engine.value === 'silicon'
  $('pauseField').hidden = $('advanced').hidden = $('newVoice').parentNode.hidden = !local()
  $('referenceField').hidden = !dialogue && profile(voice)?.kind !== 'trained'
  $('moodField').hidden = engine.value === 'silicon'
  $('cloudNote').hidden = local()
  $('cloudNote').textContent = available()
    ? '已设置密钥 · 云端调用可能计费'
    : '点击填写 API Key · 云端调用可能计费'
  $('dialogue').hidden = !local()
  $('solo').setAttribute('aria-pressed', !dialogue)
  $('dialogue').setAttribute('aria-pressed', dialogue)
  $('dialogueHint').hidden = !dialogue
  $('voiceTitle').textContent = dialogue ? '插入人物 ID' : '人物音色'
  revealVoice()
  if (local() && info.samples.includes(voice)) player.sample(voice)
  refreshCount()
}
function soloText() {
  const original = script.value
  const plain = original.replace(
    /^([ \t]*)([a-z][a-z0-9_-]{0,39})[ \t]*[：:][ \t]*/gm,
    (match, spaces, id) => (profile(id) ? spaces : match),
  )
  previousDialogue = { original, plain }
  return plain
}

function changeMode(multiple) {
  if (dialogue === multiple || !local()) return
  if (examples.includes(script.value) || !script.value.trim())
    script.value = multiple ? examples[4] : examples[0]
  else if (!multiple) script.value = soloText()
  else if (previousDialogue?.plain === script.value) script.value = previousDialogue.original
  else
    script.value = script.value
      .split('\n')
      .map((line) =>
        !line.trim() || /^\s*[a-z][a-z0-9_-]{0,39}\s*[：:]/.test(line) ? line : voice + '：' + line,
      )
      .join('\n')
  dialogue = multiple
  changeVoice(voice)
  remember()
}

function useVoice(id) {
  if (busy) return notify('请等待本次配音完成。')
  engine.value = 'local'
  if (dialogue) changeMode(false)
  changeVoice(id)
  location.hash = 'studio'
  remember()
  script.focus({ preventScroll: true })
  notify('已选用「' + label(id) + '」')
}

function replaceText(value) {
  if (
    script.value.trim() &&
    !examples.includes(script.value) &&
    script.value !== value &&
    !confirm('替换当前配音文本？')
  )
    return false
  script.value = value
  script.scrollTop = 0
  status('')
  refreshCount()
  remember()
  return true
}
$('solo').onclick = () => changeMode(false)
$('dialogue').onclick = () => changeMode(true)
$('reset').onclick = () => {
  engine.value = 'local'
  tempo.value = 100
  gap.value = 300
  $('target').value = $('seed').value = ''
  $('precise').checked = $('referenceOnly').checked = false
  changeVoice('yuzu')
  mood.value = 'auto'
  ranges()
  remember()
}
$('clear').onclick = () => {
  script.value = ''
  resume = null
  script.focus()
  status('')
  refreshCount()
  remember()
}
$('example').onclick = () =>
  replaceText(examples[dialogue ? 4 : english(voice) ? 3 : (exampleIndex = (exampleIndex + 1) % 3)])
$('import').onclick = () => $('file').click()
$('file').onchange = async (e) => {
  const file = e.target.files[0]
  e.target.value = ''
  if (!file) return
  if (file.size > 64000) return notify('请导入较短的 UTF-8 文本文件')
  const content = await file.text()
  if (!content.trim() || content.includes('\u0000')) return notify('请选取有效的文本文件')
  replaceText(content)
}
script.oninput = () => {
  status('')
  refreshCount()
  remember()
}
tempo.oninput = gap.oninput = () => {
  ranges()
  remember()
}
for (const el of [mood, $('precise'), $('seed'), $('target'), $('referenceOnly')])
  el.onchange = remember
engine.onchange = () => {
  if (!local()) {
    if (dialogue) script.value = soloText()
    dialogue = false
    $('draftState').textContent = ''
  }
  changeVoice(engines[engine.value].includes(voice) ? voice : engines[engine.value][1])
}
$('sample').onclick = async () => {
  if (!preview.paused) return preview.pause()
  player.stop()
  preview.src = local() ? '/sample/' + voice : '/ref/' + voice + '/warm.mp3'
  try {
    await preview.play()
  } catch {
    notify('暂时无法播放这个音色的样音')
  }
}
preview.onplay = () => {
  $('sample').innerHTML = icon('pause') + '暂停试听'
}
preview.onpause = preview.onended = () => {
  $('sample').innerHTML = icon('play') + '试听音色'
}

async function restore(item) {
  try {
    const data = await request(url(item) + 'project.json')
    const multi = item.voices.length > 1
    const original =
      data.text ?? data.lines.map((r) => (multi ? r.voice + '：' : '') + r.text).join('\n')
    if (busy || !replaceText(original)) return
    engine.value = item.engine
    dialogue = multi
    changeVoice(item.voice)
    script.value = original
    const first = data.lines?.[0] || data
    mood.value = data.lines?.some((r) => r.mood !== first.mood) ? 'auto' : first.mood
    tempo.value = first.tempo * 100
    gap.value = first.pause ?? 300
    $('target').value = data.target ?? ''
    $('precise').checked = !!data.precise
    $('referenceOnly').checked = !!first.referenceOnly
    $('seed').value = ''
    resume = null
    ranges()
    remember()
    player.pick(item)
    script.focus()
    window.scrollTo({ top: 0, behavior: 'smooth' })
    if (data.lines) notify('已复用文案与音色。逐句参数和版本可在「逐句编辑」中查看。')
  } catch {
    notify('读取记录失败，请检查本地文件')
  }
}

async function refresh(background = false) {
  const next = await request('/desk/info')
  if (background) {
    if (busy || library.running()) return
    const { history: oldTracks, ...before } = info
    const { history: newTracks, ...after } = next
    if (JSON.stringify(before) === JSON.stringify(after)) {
      if (JSON.stringify(oldTracks) !== JSON.stringify(newTracks)) {
        info.history = newTracks
        player.renderHistory()
      }
      return
    }
  }
  info = next
  engines.local = ['Qwen3-TTS', ...info.items.map((item) => item.id)]
  $('engineField').hidden = $('keys').hidden = !info.cloud
  $('modelState').textContent = info.local ? 'Qwen3-TTS · 本地' : '本地模型缺失'
  $('modelState').classList.toggle('off', !info.local)
  player.renderHistory()
  library.sync()
  if (ready) changeVoice(local() && !profile(voice) ? 'yuzu' : voice)
}

// Another terminal may have trained a voice or rendered a project while we were away.
window.addEventListener('focus', () => {
  if (ready && !busy && !library.running())
    refresh(true).catch(() => notify('暂时无法同步本地工作台'))
})

function lock(on) {
  busy = on
  for (const control of document.querySelectorAll(
    '.editor button,.editor textarea,.settings button:not(#make),.settings select,.settings input,#keys',
  ))
    control.disabled = on
  $('make').disabled = on && !local()
  $('make').innerHTML = on
    ? local()
      ? '停止生成'
      : '云端合成中…'
    : icon('wave') + '生成配音<kbd>⌘ ↵</kbd>'
  player.renderHistory()
  if (!on) refreshCount()
}

async function generateLocal(job) {
  const { text, voice, mood, seed, precise, dialogue, referenceOnly, tempo, pause, target } = job
  const signature = JSON.stringify({
    text,
    voice: dialogue ? null : voice,
    mood,
    seed,
    precise,
    dialogue,
    referenceOnly,
  })
  const mix = JSON.stringify({ tempo, pause, target })
  const project = await request('/video/split', {
    script: text,
    voice: dialogue ? null : voice,
    dialogue,
    seed,
    precise,
    referenceOnly,
    mood: mood === 'auto' ? null : mood,
    tempo,
    pause,
    target,
  })
  const cached = resume?.signature === signature && (!resume.done || resume.mix !== mix)
  const rows = project.lines.map((row, i) => {
    if (cached && resume.lines[i]) row.seed = resume.lines[i].seed
    return row
  })
  resume = { signature, mix, lines: rows, done: false }
  remember()
  for (let i = 0; i < rows.length; i++) {
    if (stopped) return
    status(
      '正在合成第 ' + (i + 1) + ' / ' + rows.length + ' 句' + (i === 0 ? ' · 首次需加载模型' : ''),
    )
    rows[i] = await request('/video/take', { line: rows[i] })
  }
  if (stopped) return
  $('make').disabled = true
  status('正在合并音频和字幕…')
  const result = await request('/video/export', {
    title: [...text.split('\n')[0].trim()].slice(0, 32).join(''),
    lines: rows,
    precise,
    target,
  })
  resume.done = true
  remember()
  return result
}

function config() {
  for (const key of Object.keys(credentials)) {
    $(key).value = credentials[key]
    if (info.keys[key]) $(key).placeholder = '已设置环境变量，可留空'
  }
  $('config').showModal()
  $(engine.value === 'silicon' ? 'silicon' : 'volc').focus()
}
$('configForm').onsubmit = (e) => {
  e.preventDefault()
  for (const key of Object.keys(credentials)) credentials[key] = $(key).value.trim()
  $('config').close()
  changeVoice(voice)
  notify('接口设置已应用于当前页面')
}
$('config').onclose = () => $('configForm').reset()
$('keys').onclick = $('cloudNote').onclick = config
$('cancel').onclick = () => $('config').close()
$('make').onclick = async () => {
  if (busy) {
    stopped = true
    $('make').disabled = true
    status('当前句结束后停止…')
    return
  }
  if (!available()) {
    config()
    return
  }
  if (local() && (!$('target').reportValidity() || !$('seed').reportValidity())) {
    $('advanced').open = true
    status('请检查更多设置中的时长和随机种子。', true)
    return
  }
  const job = jobSettings()
  if (!local()) {
    const { text } = job
    if (!text || len(text) > max()) return
    if (
      !confirm(
        '将 ' +
          len(text) +
          ' 个字符发送至' +
          $('engine').selectedOptions[0].textContent +
          '，可能产生费用。确认生成？',
      )
    )
      return
  }
  if (!job.text || len(job.text) > max()) return
  stopAudio()
  stopped = false
  lock(true)
  status('正在准备…')
  const start = performance.now()
  const timer = setInterval(() => {
    if (!stopped)
      $('make').textContent =
        (local() ? '停止生成' : '云端合成中') + ' · ' + time((performance.now() - start) / 1000)
  }, 1000)
  try {
    const result = local()
      ? await generateLocal(job)
      : await request('/desk/cloud', { ...job, confirm: true, key: credentials[engine.value] })
    if (!result) {
      status('已停止，保持文案和参数不变可继续生成。')
      return
    }
    await refresh()
    const item = info.history.find((row) => row.id === result.id)
    if (!item) throw Error('请刷新页面查看生成记录。')
    $('findTrack').value = ''
    player.pick(item)
    status('')
    notify('配音完成 · 耗时 ' + ((performance.now() - start) / 1000).toFixed(1) + ' 秒')
    document.querySelector('.player').scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  } catch (e) {
    status(
      e.message === 'Failed to fetch' ? '连接失败，请检查配音工作台是否正在运行。' : e.message,
      true,
    )
  } finally {
    clearInterval(timer)
    lock(false)
  }
}
window.onbeforeunload = (e) => {
  if (busy) {
    e.preventDefault()
    e.returnValue = true
  }
}
$('retryNatural').onclick = () => {
  $('target').value = ''
  $('make').click()
}
document.addEventListener('keydown', (e) => {
  if (
    (e.metaKey || e.ctrlKey) &&
    e.key === 'Enter' &&
    !busy &&
    !document.querySelector('dialog[open]') &&
    !$('workbench').hidden
  )
    $('make').click()
})
for (const button of document.querySelectorAll('[data-close]'))
  button.onclick = () => button.closest('dialog').close()

async function diagnose() {
  const box = $('systemInfo')
  box.textContent = '正在读取本机状态…'
  $('systemStatus').textContent = ''
  $('release').hidden = true
  try {
    const env = await request('/desk/doctor')
    box.replaceChildren()
    const summary = node('div', 'bar systemLine')
    summary.append(
      node('strong', '', env.machine + ' · Python ' + env.python),
      node('span', env.ready ? 'good' : 'warning', env.ready ? '环境就绪' : '环境不完整'),
    )
    box.append(summary)
    for (const model of Object.values(env.models)) {
      const row = node('div', 'systemLine')
      const header = node('div', 'bar')
      header.append(
        node(
          'strong',
          '',
          model.name.includes('VoiceDesign') ? '声音设计 · VoiceDesign' : '配音与训练 · Base',
        ),
        node('span', model.ready ? 'good' : 'warning', model.ready ? '已安装' : '缺失'),
      )
      row.append(header, node('small', '', model.name))
      if (!model.ready) command(row, '在终端恢复模型', model.restore)
      box.append(row)
    }
    const ffmpeg = node('div', 'bar systemLine')
    ffmpeg.append(
      node('strong', '', '音频处理 · FFmpeg'),
      node('span', env.ffmpeg ? 'good' : 'warning', env.ffmpeg ? '可用' : '不可用'),
    )
    const data = node('div', 'systemLine')
    data.append(
      node('strong', '', '本地文件 · 剩余 ' + env.freeGB + ' GB'),
      node('code', '', env.data),
    )
    box.append(ffmpeg, data)
    if (env.resourceIssues.length)
      box.append(node('p', 'error', '资源异常 · ' + env.resourceIssues.join('、')))
    $('release').hidden = !env.loaded
    $('systemStatus').textContent = env.loaded
      ? 'Base 模型已加载，释放后下次配音会重新加载。'
      : 'Base 模型将在需要时加载。'
  } catch (e) {
    box.textContent = e.message
  }
}
$('modelState').onclick = () => {
  $('system').showModal()
  diagnose()
}
$('release').onclick = async () => {
  try {
    await request('/desk/release', {})
    await diagnose()
    $('systemStatus').textContent = '模型已释放。'
  } catch (e) {
    $('systemStatus').textContent = e.message
  }
}
const quote = (value) => "'" + String(value).replaceAll("'", "'\\''") + "'"
$('agent').onclick = () => {
  const box = $('commands')
  box.replaceChildren()
  const job = jobSettings()
  if (local() && job.text) {
    const args = [
      job.dialogue ? '--dialogue' : '--voice ' + job.voice,
      '--text ' + quote(job.text),
      '--tempo ' + job.tempo,
      '--pause ' + job.pause,
      job.precise ? '--precise' : '--no-precise',
    ]
    if (job.mood !== 'auto') args.push('--mood ' + job.mood)
    if (job.seed != null) args.push('--seed ' + job.seed)
    if (job.target != null) args.push('--target ' + job.target)
    if (job.referenceOnly) args.push('--reference-only')
    command(box, '按当前文案配音', './voice render ' + args.join(' '))
  }
  command(box, '查看全部能力', './voice schema')
  command(box, '列出人物', './voice voices')
  command(
    box,
    '使用五段小柚样音训练示例人物',
    './voice train yuzu-demo --name 小柚试练 --dataset audio/yuzu/manifest.json',
  )
  command(box, '检查本地环境', './voice doctor --verify')
  $('cli').showModal()
}

function route() {
  const show = location.hash === '#voices'
  stopAudio()
  library.stop()
  $('library').hidden = !show
  $('workbench').hidden = show
  for (const [id, active] of [
    ['voicesTab', show],
    ['deskTab', !show],
  ]) {
    $(id).classList.toggle('active', active)
    if (active) $(id).setAttribute('aria-current', 'page')
    else $(id).removeAttribute('aria-current')
  }
  if (show) library.sync()
  else {
    player.draw()
    revealVoice()
  }
  window.scrollTo(0, 0)
}

async function start() {
  await refresh()
  if (!loadDraft()) {
    script.value = examples[0]
    changeVoice('yuzu')
  }
  ready = true
  ranges()
  lock(false)
  if (info.history[0]) player.pick(info.history[0])
  window.addEventListener('hashchange', route)
  route()
  if (!info.local) status('本地千问模型缺失，请点击右上角查看恢复方法。', true)
}
start().catch((e) => status('启动失败，' + e.message, true))
