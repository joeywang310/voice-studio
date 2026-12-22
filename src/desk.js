'use strict'
const $ = (id) => document.getElementById(id)
const icon = (name, cls = '') =>
  '<svg aria-hidden="true" class="' + cls + '"><use href="#' + name + '"/></svg>'
const voices = {
  peach: ['甜美桃子', '中文 · 模拟', '#ffd9df', '#934057', '#fa93a0', '#ffc9ae'],
  yuzu: ['小柚', '中文 · 原创', '#ffedbd', '#60362b', '#f4a52c', '#ffd3ab'],
  dacey: ['Dacey', '美式英语', '#d6e7ff', '#533333', '#6089db', '#f6b190'],
  claire: ['Claire', '温柔女声', '#dbebff', '#593249', '#90aaff', '#ffcbab'],
  diana: ['Diana', '欢快女声', '#ffeead', '#54291a', '#f3b830', '#ffbd86'],
  bella: ['Bella', '激情女声', '#ffcde8', '#483143', '#de79ae', '#fbc29e'],
  alex: ['Alex', '男声', '#e1dafc', '#292131', '#8b71f5', '#f5b791'],
}
const engines = {
  local: ['Qwen3-TTS', 'peach', 'yuzu', 'dacey'],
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
]
const audio = $('audio'),
  preview = $('preview'),
  script = $('script'),
  engine = $('engine'),
  mood = $('mood'),
  tempo = $('tempo'),
  gap = $('gap')
let voice = 'peach',
  info = { history: [], keys: {}, samples: [] },
  current,
  expanded = false,
  busy = false,
  stopped = false,
  toastTimer,
  exampleIndex = 0,
  peaks = [],
  resume
const credentials = { volc: '', silicon: '' }
const local = () => engine.value === 'local'
const len = (s) => [...s].length
const max = () => (local() ? 6000 : 1000)
const time = (s) =>
  String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(Math.floor(s % 60)).padStart(2, '0')
const url = (item) => (item.engine === 'local' ? '/video/' : '/cloud/') + item.id + '/'
const fileName = (t) => t.replace(/[\\/:*?"<>|]/g, '_')
const label = (v) => voices[v]?.[0] || info.voices?.[v] || v
const available = () => local() || credentials[engine.value] || info.keys[engine.value]
function notify(message) {
  clearTimeout(toastTimer)
  $('toast').textContent = message
  $('toast').hidden = false
  toastTimer = setTimeout(() => ($('toast').hidden = true), 3300)
}
async function request(path, body) {
  const r = await fetch(
    path,
    body
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      : {},
  )
  const data = await r.json().catch(() => ({ error: '服务响应异常，请检查启动窗口。' }))
  if (!r.ok || data.error) throw Error(data.error || '操作失败')
  return data
}
// Geometric portraits drawn here so the picker works without external assets.
function avatar(id) {
  const [, , bg, hair, accent, skin] = voices[id] || voices.peach
  const blond = id === 'dacey',
    bun = id === 'yuzu' || id === 'diana',
    short = id === 'alex'
  const color = blond ? '#c57936' : hair
  return `<svg class="avatar" viewBox="0 0 64 64" aria-hidden="true">
 <circle cx="32" cy="32" r="32" fill="${bg}"/>
 <g fill="${color}">${bun ? '<circle cx="31" cy="12" r="10"/>' : ''}
 <path d="M13 33Q12 11 32 10Q52 10 51 34L${short ? '48 38H16' : '54 50Q32 61 10 50'}Z"/></g>
 <path d="M13 57Q15 48 32 47Q49 48 51 57Q33 71 13 57" fill="${accent}"/>
 <rect x="28" y="40" width="8" height="13" rx="4" fill="${skin}"/>
 <rect x="16" y="15" width="32" height="33" rx="15" fill="${skin}"/>
 <path fill="${color}" d="${blond ? 'M13 38Q11 10 32 10Q51 9 50 37Q44 28 40 19Q34 29 17 29Z' : bun ? 'M14 35Q11 13 33 12Q53 13 50 36Q44 31 40 23Q35 28 24 28L25 24Q20 30 15 31Z' : 'M14 36Q10 10 32 11Q53 10 50 36L46 28Q35 28 27 20Q26 26 18 29Z'}"/>
 <g fill="#44232c"><ellipse cx="25" cy="33" rx="1.55" ry="2.25"/><ellipse cx="39" cy="33" rx="1.55" ry="2.25"/></g>
 <path d="M29 39q3 3 6 0" fill="none" stroke="#a54b45" stroke-width="1.5"/>
 <g fill="#f28177" opacity=".56"><ellipse cx="22" cy="37" rx="3" ry="1.7"/><ellipse cx="42" cy="37" rx="3" ry="1.7"/></g>
 <path d="M12 34C6 2 57 1 52 34" fill="none" stroke="${accent}" stroke-width="4"/>
 <g fill="${accent}" stroke="#fff" stroke-width="1.6"><rect x="8" y="29" width="9" height="14" rx="4"/><rect x="47" y="29" width="9" height="14" rx="4"/></g></svg>`
}
function refreshCount() {
  const n = len(script.value)
  $('count').textContent = n + ' / ' + max()
  $('count').classList.toggle('over', n > max())
  const english = (script.value.match(/[A-Za-z]+/g) || []).length
  const duration = Math.ceil(
    (len(script.value.replace(/[A-Za-z\s]/g, '')) / 5.4 + english / 2.5) / (tempo.value / 100),
  )
  $('estimate').innerHTML = duration ? icon('clock') + '预计 ' + time(duration) : ''
  if (!busy) $('make').disabled = !script.value.trim() || n > max() || (local() && !info.local)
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
function changeVoice(next) {
  preview.pause()
  if (!busy) status('')
  if (next === 'dacey' && examples.slice(0, 3).includes(script.value)) script.value = examples[3]
  if (voice === 'dacey' && next !== 'dacey' && script.value === examples[3])
    script.value = examples[exampleIndex]
  voice = next
  const names = engines[engine.value].slice(1)
  $('voices').replaceChildren(
    ...names.map((id) => {
      const b = document.createElement('button')
      b.className = 'voice'
      b.setAttribute('aria-pressed', id === voice)
      const hint =
        id === 'dacey' && local()
          ? '英文 · 模拟'
          : engine.value === 'volc' && id === 'peach'
            ? '中文 · 原声'
            : voices[id]?.[1] || (info.english.includes(id) ? '英文 · 人物' : '中文 · 人物')
      b.innerHTML = avatar(id) + icon('check', 'badge') + '<span></span><small>' + hint + '</small>'
      b.querySelector('span').textContent = label(id)
      b.onclick = () => {
        changeVoice(id)
        $('voices').children[names.indexOf(id)].focus({ preventScroll: true })
      }
      return b
    }),
  )
  const prev = mood.value
  mood.replaceChildren(
    ...Object.entries(moods)
      .filter(([id]) => local() || id !== 'auto')
      .map(([id, s]) => new Option(s, id)),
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
  $('pauseField').hidden = !local()
  $('moodField').hidden = engine.value === 'silicon'
  $('cloudNote').hidden = local()
  $('cloudNote').textContent = available()
    ? '已设置密钥 · 云端调用可能计费'
    : '点击填写 API Key · 云端调用可能计费'
  refreshCount()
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
  refreshCount()
  return true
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
$('reset').onclick = () => {
  engine.value = 'local'
  tempo.value = 100
  gap.value = 300
  changeVoice('peach')
  mood.value = 'auto'
  ranges()
}
$('clear').onclick = () => {
  script.value = ''
  script.focus()
  refreshCount()
}
$('example').onclick = () =>
  replaceText(examples[voice === 'dacey' ? 3 : (exampleIndex = (exampleIndex + 1) % 3)])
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
}
tempo.oninput = gap.oninput = ranges
engine.onchange = () =>
  changeVoice(engines[engine.value].includes(voice) ? voice : engines[engine.value][1])
$('sample').onclick = async () => {
  if (!preview.paused) return preview.pause()
  audio.pause()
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
function makeLink(item, file, caption) {
  const a = document.createElement('a')
  a.href = url(item) + file
  a.download = fileName(item.title) + '.' + file.split('.').at(-1)
  a.textContent = caption
  return a
}
function renderHistory() {
  const rows = info.history
  $('more').hidden = rows.length <= 3
  $('more').innerHTML = (expanded ? '收起' : '查看全部') + icon('chev')
  $('more').querySelector('svg').style.transform = expanded ? 'rotate(180deg)' : ''
  $('list').replaceChildren(
    ...rows.slice(0, expanded ? rows.length : 3).map((r) => {
      const row = document.createElement('div')
      const playing = current?.id === r.id && !audio.paused
      const title = document.createElement('button')
      title.textContent = r.title
      title.title = r.title
      title.className = 'title'
      title.onclick = () => pick(r, true)
      const action = document.createElement('button')
      action.className = 'round'
      action.innerHTML = icon(playing ? 'pause' : 'play')
      action.title = playing ? '暂停' : '播放'
      action.onclick = title.onclick
      const who = document.createElement('span')
      who.className = 'speaker'
      who.innerHTML = avatar(r.voice)
      who.append(label(r.voice))
      const engineTag = document.createElement('span')
      engineTag.className = 'tag'
      engineTag.textContent = engines[r.engine][0]
      const clock = document.createElement('span')
      clock.textContent = time(Math.round(r.duration))
      const date = document.createElement('time')
      date.textContent = new Date(r.saved).toLocaleString('zh-CN', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      })
      const reuse = document.createElement('button')
      reuse.title = '复用文案与音色'
      reuse.innerHTML = icon('reuse')
      reuse.onclick = () => restore(r)
      reuse.disabled = busy
      const down = makeLink(r, 'voice.mp3', '')
      down.title = '下载 MP3'
      down.innerHTML = icon('down')
      row.className = 'record' + (playing ? ' playing' : '')
      row.append(action, title, who, engineTag, clock, date, reuse, down)
      return row
    }),
  )
}
$('more').onclick = () => {
  expanded = !expanded
  renderHistory()
}
async function restore(item) {
  try {
    const data = await request(url(item) + 'project.json')
    const original = data.text ?? data.lines.map((r) => r.text).join('\n')
    if (busy || !replaceText(original)) return
    engine.value = item.engine
    changeVoice(item.voice)
    script.value = original
    const first = data.lines?.[0] || data
    mood.value = data.lines?.some((r) => r.mood !== first.mood) ? 'auto' : first.mood
    tempo.value = first.tempo * 100
    gap.value = first.pause ?? 300
    ranges()
    pick(item, false)
    script.focus()
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch {
    notify('读取记录失败，请检查本地文件')
  }
}
const canvas = $('waveform'),
  ctx = canvas.getContext('2d')
function draw() {
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    dpr = window.devicePixelRatio || 1
  if (!w || !h) return
  canvas.width = w * dpr
  canvas.height = h * dpr
  ctx.scale(dpr, dpr)
  const n = Math.floor(w / 4),
    ratio = audio.currentTime / (audio.duration || 1)
  for (let i = 0; i < n; i++) {
    const slice = peaks.slice(
      Math.floor((i * peaks.length) / n),
      Math.ceil(((i + 1) * peaks.length) / n),
    )
    const size = Math.max(3, Math.min(1, Math.max(0, ...slice) ** 1.18 * 1.25) * (h - 3))
    ctx.fillStyle = i / n < ratio ? '#5840dc' : peaks.length ? '#9485ef' : '#c4bef1'
    ctx.beginPath()
    ctx.roundRect((i * w) / n, (h - size) / 2, 2.5, size, 1.25)
    ctx.fill()
  }
}
new ResizeObserver(draw).observe(canvas)
async function waveform(item) {
  try {
    const data = await (await fetch(url(item) + 'voice.mp3')).arrayBuffer()
    if (current !== item) return
    const decoder = new OfflineAudioContext(1, 1, 8000)
    const signal = (await decoder.decodeAudioData(data)).getChannelData(0)
    if (current !== item) return
    const block = Math.ceil(signal.length / 720),
      values = []
    for (let i = 0; i < signal.length; i += block) {
      let energy = 0
      for (let j = i; j < Math.min(signal.length, i + block); j++) energy += signal[j] ** 2
      values.push(Math.sqrt(energy / block))
    }
    const scale = Math.max(0.001, ...values)
    peaks = values.map((x) => x / scale)
    draw()
  } catch {
    if (current === item) notify('无法读取音频波形，请尝试直接播放')
  }
}
function pick(item, play = false) {
  if (current?.id !== item?.id || !item) {
    audio.pause()
    current = item
    peaks = []
    draw()
    $('track').textContent = item?.title || '音频试听'
    $('details').textContent = item
      ? label(item.voice) +
        '  ·  ' +
        engines[item.engine][0] +
        '  ·  ' +
        (item.engine === 'local' ? '本地生成' : '云端生成')
      : '生成配音后，在这里试听和下载'
    $('toggle').disabled = $('download').disabled = $('position').disabled = !item
    $('elapsed').textContent = '00:00'
    $('duration').textContent = time(Math.round(item?.duration || 0))
    $('position').value = 0
    if (!item) return
    const links = [makeLink(item, 'voice.mp3', 'MP3 音频'), makeLink(item, 'voice.wav', 'WAV 音频')]
    if (item.engine === 'local')
      links.push(
        makeLink(item, 'captions.srt', 'SRT 字幕'),
        makeLink(item, 'video.zip', '完整剪辑包'),
      )
    $('menu').replaceChildren(...links)
    audio.src = url(item) + 'voice.mp3'
    waveform(item)
  }
  if (play) toggle()
}
async function toggle() {
  preview.pause()
  if (!audio.paused) return audio.pause()
  try {
    await audio.play()
  } catch {
    notify('播放失败，请检查音频文件')
  }
}
$('toggle').onclick = toggle
audio.onplay =
  audio.onpause =
  audio.onended =
    () => {
      $('toggle').innerHTML = icon(audio.paused ? 'play' : 'pause')
      $('toggle').setAttribute('aria-label', audio.paused ? '播放' : '暂停')
      renderHistory()
    }
audio.ontimeupdate = () => {
  $('elapsed').textContent = time(audio.currentTime)
  $('position').value = (1000 * audio.currentTime) / (audio.duration || 1)
  draw()
}
$('position').oninput = (e) => {
  if (audio.duration) audio.currentTime = (audio.duration * e.target.value) / 1000
}
function menu(open) {
  $('menu').hidden = !open
  $('download').setAttribute('aria-expanded', open)
}
document.addEventListener('click', (e) =>
  menu(Boolean(e.target.closest('#download')) && $('menu').hidden),
)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') menu(false)
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && !busy && !$('config').open) $('make').click()
})
async function refresh() {
  info = await request('/desk/info')
  const custom = Object.keys(info.voices).filter((id) => !Object.hasOwn(voices, id))
  engines.local = ['Qwen3-TTS', 'peach', 'yuzu', 'dacey', ...custom]
  info.samples.push(...custom)
  $('modelState').textContent = info.local ? '本地模型可用' : '本地模型缺失'
  $('modelState').classList.toggle('off', !info.local)
  renderHistory()
}
function status(text, error = false) {
  $('status').hidden = !text
  $('status').textContent = text
  $('status').classList.toggle('error', error)
}
function lock(on) {
  busy = on
  for (const control of document.querySelectorAll(
    '.editor button,.editor textarea,.settings button:not(#make),.settings select,.settings input,#keys',
  ))
    control.disabled = on
  $('make').disabled = on && !local()
  $('make').innerHTML = on ? (local() ? '停止生成' : '云端合成中…') : icon('wave') + '生成配音'
  renderHistory()
  if (!on) refreshCount()
}
async function generateLocal(job) {
  const signature = JSON.stringify(job)
  if (resume?.signature !== signature) {
    const { lines } = await request('/video/split', { voice, script: job.text })
    for (const row of lines) {
      if (job.mood !== 'auto') {
        row.mood = job.mood
        row.strength = job.mood === 'natural' || voice === 'dacey' ? 0 : 0.75
      }
      row.tempo = job.tempo
      row.pause = Number(gap.value)
    }
    lines.at(-1).pause = 100
    resume = { signature, lines }
  }
  const rows = resume.lines
  for (let i = 0; i < rows.length; i++) {
    if (stopped) return
    if (rows[i].take) continue
    status(
      '正在合成第 ' + (i + 1) + ' / ' + rows.length + ' 句' + (i === 0 ? ' · 首次需加载模型' : ''),
    )
    rows[i] = await request('/video/take', { line: rows[i] })
  }
  if (stopped) return
  $('make').disabled = true
  status('正在合并音频和字幕…')
  const result = await request('/video/export', {
    title: [...job.text.split('\n')[0].trim()].slice(0, 32).join(''),
    lines: rows,
  })
  resume = null
  return result
}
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
  const job = {
    engine: engine.value,
    text: script.value.trim(),
    voice,
    mood: mood.value,
    tempo: tempo.value / 100,
  }
  if (!job.text || len(job.text) > max()) return
  if (
    !local() &&
    !confirm(
      '将 ' +
        len(job.text) +
        ' 个字符发送至' +
        engine.selectedOptions[0].textContent +
        '，可能产生费用。确认生成？',
    )
  )
    return
  preview.pause()
  audio.pause()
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
      ? await generateLocal({ ...job, pause: Number(gap.value) })
      : await request('/desk/cloud', { ...job, confirm: true, key: credentials[engine.value] })
    if (!result) {
      status('已停止，保持文案和参数不变可继续生成。')
      return
    }
    await refresh()
    const item = info.history.find((row) => row.id === result.id)
    if (!item) throw Error('请刷新页面查看生成记录。')
    pick(item)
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
async function start() {
  $('make').disabled = true
  await refresh()
  script.value = examples[0]
  changeVoice('peach')
  ranges()
  pick(info.history[0])
}
start().catch(() => status('启动失败，请重新打开配音工作台。', true))
