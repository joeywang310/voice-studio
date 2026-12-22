'use strict'
const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s))
const create = (tag) => document.createElement(tag)
const player = $('#sound'),
  title = $('#title'),
  setList = $('#lines'),
  sheet = $('#sheetModal')
let model,
  lines = [],
  active = '',
  playing = null,
  busy = false,
  halt = false,
  modified = false,
  undoState,
  drawing = 0,
  samples = []
let url = '',
  seconds = 0
function status(message, error = false) {
  $('#status').textContent = message
  $('#status').classList.toggle('error', error)
}
function error(e) {
  status(e.message || '本机服务没有响应，请重新启动。', true)
}
async function api(path, data) {
  const options =
    data === undefined
      ? {}
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
        }
  const r = await fetch('/video/' + path, options)
  if (!r.headers.get('Content-Type')?.includes('application/json'))
    throw Error('文件不存在或本地服务已关闭。')
  const v = await r.json()
  if (!r.ok) throw Error(v.error || '操作失败，请检查输入。')
  return v
}
function options(el, map, selected) {
  el.replaceChildren(...Object.entries(map).map(([k, v]) => new Option(v, k)))
  if (selected) el.value = selected
}
function time(t) {
  return Math.floor(t / 60) + ':' + String(Math.floor(t % 60)).padStart(2, '0')
}
function randomSeed() {
  return crypto.getRandomValues(new Uint32Array(1))[0] >>> 1
}
function buttonIcon(b, id) {
  b.querySelector('use').setAttribute('href', '#' + id)
}
function grow(text) {
  text.style.height = 'auto'
  text.style.height = text.scrollHeight + 1 + 'px'
}
function settings() {
  return {
    target: $('#target').value ? Number($('#target').value) : null,
    precise: $('#precise').checked,
  }
}
function applySettings(data) {
  $('#target').value = data.target ?? ''
  $('#precise').checked = data.precise ?? true
}
$('#target').oninput = mark
$('#precise').onchange = mark
function variants(i) {
  const row = lines[i]
  const box = $$('article')[i].querySelector('.versions')
  box.replaceChildren()
  const seeds = row.variants || []
  for (const [n, seed] of seeds.entries()) {
    const b = create('button')
    b.textContent = '▶ ' + 'ABCDEF'[n]
    b.title = '选用并试听此版本'
    b.setAttribute('aria-pressed', seed === row.seed)
    b.disabled = busy
    b.onclick = async () => {
      if (seed !== row.seed) {
        keepUndo()
        lock(true)
        try {
          const take = await api('take', { line: { ...row, seed } })
          Object.assign(row, take)
          mark()
          variants(i)
        } catch (e) {
          error(e)
          return
        } finally {
          lock(false)
        }
      }
      stopSound()
      play(i)
    }
    box.append(b)
  }
}
async function compare(i) {
  if (busy) return
  keepUndo()
  stopSound()
  lock(true)
  try {
    const row = lines[i]
    const first = row.take ? row.seed : null
    for (let n = 0; n < 3; n++) {
      status('第 ' + (i + 1) + ' 句 · 生成候选 ' + (n + 1) + ' / 3')
      await record(i, Boolean(row.take))
    }
    if (first !== null && row.variants.includes(first))
      Object.assign(row, await api('take', { line: { ...row, seed: first } }))
    status('点击版本即可选用并试听，保留最近六版。')
  } catch (e) {
    error(e)
  } finally {
    render()
    lock(false)
  }
}
async function saveCharacter(i) {
  const line = lines[i]
  if (!line.take) return status('请先生成并选定一个版本。', true)
  const name = prompt('人物名称（当前录音将用作固定参考，请确认台词读音正确）')
  if (!name) return
  const id = prompt('唯一人物 ID，用小写英文字母开头，可含数字、- 和 _')
  if (!id) return
  lock(true)
  try {
    Object.assign(model, await api('character', { id, name, line }))
    options($('#newVoice'), model.voices, id)
    render()
    status('已保存人物「' + name + '」，可在新建或分句音色中选择。')
  } catch (e) {
    error(e)
  } finally {
    lock(false)
  }
}

function total() {
  const done = lines.filter((l) => l.take).length
  $('#count').textContent =
    lines.length +
    ' 句  ·  ' +
    lines.reduce((n, l) => n + l.text.length, 0) +
    ' 字符  ·  已配 ' +
    done +
    '/' +
    lines.length
  $('#make span').textContent = done < lines.length ? '配音并导出' : '导出剪辑包'
}
function lock(v, stop = false) {
  busy = v
  for (const el of $$(
    '#lines button:not(.listen), #lines select, #lines textarea, #lines input, #target, #precise, #new, #add, #history button, #import, #title, #undo, #saveDraft',
  ))
    el.disabled = v
  $('#make').disabled = v
  $('#make').hidden = v && stop
  $('#halt').hidden = !v || !stop
  $('#halt').disabled = false
  if (!v) updateStates()
}
function keepUndo(previousTitle = title.value) {
  undoState = {
    lines: structuredClone(lines),
    title: previousTitle,
    ...settings(),
    active,
    modified,
  }
  $('#undo').hidden = false
}
function mark() {
  if (!modified) {
    stopSound()
    $('#master').hidden = true
    modified = true
    url = ''
    drawing++
    status('有未导出的修改，已录好的句子会保留。')
    $$('#history button').forEach((b) => b.classList.remove('active'))
  }
  total()
}
function resetLine(i) {
  delete lines[i].take
  delete lines[i].variants
  variants(i)
  if (playing === i) stopSound()
  mark()
  updateStates()
}
function updateStates() {
  const cards = $$('article')
  lines.forEach((row, i) => {
    const el = cards[i]
    if (!el) return
    const ready = !!row.take
    el.classList.toggle('pending', !ready)
    el.querySelector('.listen').disabled = !ready
    el.querySelector('.state').textContent = ready ? '已配音' : '待生成'
    el.querySelector('.redo span').textContent = ready ? '重录' : '生成'
    el.querySelector('.strength').hidden =
      model.english.includes(row.voice) || row.mood === 'natural'
    el.querySelector('.mood').dataset.key = row.mood
    const reference = el.querySelector('.reference')
    reference.hidden = !model.items.some((item) => item.id === row.voice && item.kind === 'trained')
    reference.value = row.referenceOnly ? 'original' : 'trained'
  })
  total()
}
function insert(i) {
  if (lines.length >= 80) return status('每次最多制作 80 句。', true)
  keepUndo()
  const voice = lines[Math.max(i - 1, 0)]?.voice || 'yuzu'
  lines.splice(i, 0, {
    text: '',
    voice,
    mood: 'natural',
    strength: 0,
    tempo: 1,
    seed: randomSeed(),
    pause: 300,
  })
  mark()
  render()
  $$('.words')[i].focus()
}
function render() {
  stopSound()
  setList.replaceChildren()
  lines.forEach((row, i) => {
    const el = $('#lineTpl').content.firstElementChild.cloneNode(true)
    const field = (name) => el.querySelector('.' + name)
    field('idx').textContent = String(i + 1).padStart(2, '0')
    field('words').value = row.text
    const reading = field('reading')
    const spoken = field('spoken')
    reading.hidden = !row.spokenText
    spoken.value = row.spokenText || row.text
    let firstInput = true
    field('words').onfocus = spoken.onfocus = () => {
      firstInput = true
    }
    field('words').oninput = spoken.oninput = (e) => {
      if (firstInput) {
        keepUndo()
        firstInput = false
      }
      const previous = row.spokenText || row.text
      e.target.value = e.target.value.replace(/[\r\n]+/g, ' ')
      if (e.target === spoken) {
        const value = spoken.value.trim()
        if (value && value !== row.text.trim()) row.spokenText = value
        else delete row.spokenText
      } else {
        row.text = e.target.value
        if (!row.spokenText) spoken.value = row.text
      }
      grow(e.target)
      // Editing the subtitle alone does not invalidate the selected performance.
      if (previous === (row.spokenText || row.text)) mark()
      else resetLine(i)
    }
    field('clearReading').onclick = () => {
      if (row.spokenText) {
        keepUndo()
        delete row.spokenText
        resetLine(i)
      }
      reading.hidden = true
      spoken.value = row.text
    }
    for (const [key, choices] of [
      ['voice', model.voices],
      ['mood', model.moods],
    ]) {
      options(field(key), choices, row[key])
      field(key).onchange = (e) => {
        keepUndo()
        row[key] = e.target.value
        if (key === 'voice') delete row.referenceOnly
        row.strength = model.english.includes(row.voice) || row.mood === 'natural' ? 0 : 0.75
        strengthValue()
        resetLine(i)
      }
    }
    field('reference').onchange = (e) => {
      keepUndo()
      if (e.target.value === 'original') row.referenceOnly = true
      else delete row.referenceOnly
      resetLine(i)
    }
    function strengthValue() {
      const sel = field('strength')
      if (!Array.from(sel.options).some((o) => +o.value === row.strength))
        sel.add(new Option('微调 ×' + row.strength, row.strength))
      sel.value = Array.from(sel.options).find((o) => +o.value === row.strength).value
    }
    strengthValue()
    field('strength').onchange = (e) => {
      keepUndo()
      row.strength = +e.target.value
      resetLine(i)
    }
    for (const [name, key] of [
      ['tempo', 'tempo'],
      ['silence', 'pause'],
    ]) {
      const box = field(name)
      box.value = row[key]

      box.onchange = () => {
        const n = Number(box.value)
        if (
          !box.value ||
          !Number.isFinite(n) ||
          n < +box.min ||
          n > +box.max ||
          (key === 'pause' && !Number.isInteger(n))
        ) {
          box.value = row[key]
          status('语速可填 0.8 至 1.2，停顿可填 0 至 3000 毫秒。', true)
          return
        }
        if (row[key] !== n) {
          keepUndo()
          row[key] = n
          mark()
        }
      }
    }
    field('listen').onclick = () => play(i)
    field('redo').onclick = () => remake(i)
    for (const b of el.querySelectorAll('[data-op]')) {
      const op = b.dataset.op
      if (
        (i === 0 && op === 'up') ||
        (i === lines.length - 1 && op === 'down') ||
        (lines.length === 1 && op === 'remove')
      )
        b.hidden = true
      b.onclick = () => {
        el.querySelector('details').open = false
        if (op === 'pronounce') {
          reading.hidden = false
          spoken.value = row.spokenText || row.text
          grow(spoken)
          spoken.focus()
          return
        }
        if (op === 'insert') return insert(i + 1)
        keepUndo()
        if (op === 'remove') lines.splice(i, 1)
        else {
          const j = i + (op === 'up' ? -1 : 1)
          ;[lines[j], lines[i]] = [lines[i], lines[j]]
        }
        mark()
        render()
      }
    }
    field('compare').onclick = () => compare(i)
    field('character').onclick = () => saveCharacter(i)
    setList.append(el)
    variants(i)
    grow(field('words'))
    if (!reading.hidden) grow(spoken)
  })
  updateStates()
}
function renderHistory() {
  $('#history').replaceChildren()
  $('#number').textContent = model.history.length
  for (const p of model.history) {
    const b = create('button'),
      t = create('strong'),
      s = create('small')
    t.textContent = p.title
    s.textContent =
      time(p.duration) +
      (p.saved
        ? '  ·  ' +
          new Date(p.saved * 1000).toLocaleString('zh-CN', {
            month: 'numeric',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
          })
        : '')
    b.title = p.title
    b.append(t, s)
    b.classList.toggle('active', p.id === active && !modified)
    b.onclick = async () => {
      if (!canLeave()) return
      lock(true)
      try {
        await openProject(await api(p.id + '/project.json'), p.id)
      } catch (e) {
        error(e)
      } finally {
        lock(false)
      }
    }
    $('#history').append(b)
  }
}
function canLeave() {
  return !busy && (!modified || confirm('切换项目会离开当前草稿。确定继续吗？'))
}
function newWork(name, data) {
  stopSound()
  active = ''
  applySettings({})
  lines = data
  title.value = name
  modified = true
  undoState = null
  $('#empty').hidden = true
  $('#work').hidden = false
  $('#master').hidden = true
  $('#undo').hidden = true
  render()
  renderHistory()
}
async function openProject(data, id = '') {
  const restored = await api('restore', data)
  newWork(restored.title, restored.lines)
  applySettings({ ...data, precise: data.precise ?? false })
  modified = !id
  active = id
  if (id) {
    window.history.replaceState(null, '', '#' + id)
    renderHistory()
    showMaster(id, data.duration)
    status('已打开本地成品，可逐句试听或重录。')
  } else status('项目已载入，缺少的录音可在本机重新生成。')
}
function showMaster(id, duration) {
  const base = '/video/' + id + '/'
  const safe = title.value.trim().replace(/[\\/:*?"<>|]/g, '_')
  const items = {
    zip: 'video.zip',
    wav: 'voice.wav',
    mp3: 'voice.mp3',
    srt: 'captions.srt',
    sub: 'lines.srt',
    json: 'project.json',
  }
  for (const [k, v] of Object.entries(items)) {
    const link = $('#' + k)
    link.href = base + v
    link.download = safe + '-' + v
  }
  url = base + items.mp3
  seconds = duration
  $('#master').hidden = false
  showPosition(0)
  drawWave(url)
}
async function drawWave(src) {
  const ticket = ++drawing
  samples = []
  paint(0)
  try {
    if (seconds > 900) return
    const buffer = await (await fetch(src)).arrayBuffer()
    const ctx = new OfflineAudioContext(1, 1, 12000)
    const ch = (await ctx.decodeAudioData(buffer)).getChannelData(0)
    if (ticket !== drawing) return
    const bars = 160,
      n = Math.ceil(ch.length / bars)
    for (let i = 0; i < bars; i++) {
      let peak = 0
      for (let j = i * n; j < Math.min(ch.length, (i + 1) * n); j++)
        peak = Math.max(peak, Math.abs(ch[j]))
      samples.push(peak)
    }
    paint(+$('#seek').value / 1000)
  } catch {
    /* the seek bar still works without Web Audio */
  }
}
function paint(part) {
  const c = $('#bars'),
    ctx = c.getContext('2d')
  ctx.clearRect(0, 0, c.width, c.height)
  const bars = samples.length || 120,
    w = c.width / bars
  for (let i = 0; i < bars; i++) {
    const h = samples.length ? Math.max(4, c.height * Math.sqrt(samples[i])) : 6
    ctx.fillStyle = i / bars < part ? '#f7f7ff' : '#a5a0f2'
    ctx.fillRect(i * w, (c.height - h) / 2, w * 0.62, h)
  }
  ctx.fillStyle = '#fff'
  ctx.fillRect(Math.max(0, c.width * part - 2), 0, 4, c.height)
}
function showPosition(t) {
  const fraction = seconds ? Math.min(1, t / seconds) : 0
  $('#seek').value = Math.round(1000 * fraction)
  $('#elapsed').textContent = time(t) + ' / ' + time(seconds)
  paint(fraction)
}
function stopSound() {
  player.pause()
  buttonIcon($('#allPlay'), 'play')
  $$('.listen').forEach((b) => buttonIcon(b, 'play'))
  $$('article').forEach((a) => a.classList.remove('playing'))
  playing = null
}
async function play(i, at) {
  const same = playing === i
  if (same && !player.paused && at == null) {
    player.pause()
    return
  }
  if (!same) {
    stopSound()
    const src = i === -1 ? url : '/video/takes/' + lines[i].take + '.wav'
    player.src = src
    playing = i
  }
  if (at != null) player.currentTime = at
  player.playbackRate = i === -1 ? 1 : lines[i].tempo
  try {
    await player.play()
  } catch (e) {
    if (e.name !== 'AbortError') status('录音无法播放，请重新生成。', true)
  }
}
player.onplay = () => {
  if (playing === null) return
  const b = playing === -1 ? $('#allPlay') : $$('.listen')[playing]
  if (b) buttonIcon(b, 'pause')
  if (playing >= 0) $$('article')[playing]?.classList.add('playing')
}
player.onpause = () => {
  if (!player.paused) return
  buttonIcon($('#allPlay'), 'play')
  $$('.listen').forEach((b) => buttonIcon(b, 'play'))
  $$('article').forEach((a) => a.classList.remove('playing'))
}
player.ontimeupdate = () => {
  if (playing === -1) showPosition(player.currentTime)
}
player.onended = () => {
  if (playing === -1) showPosition(0)
  stopSound()
}
$('#allPlay').onclick = () =>
  play(-1, playing === -1 ? undefined : (+$('#seek').value / 1000) * seconds)
$('#seek').oninput = (e) => {
  const at = (seconds * e.target.value) / 1000
  showPosition(at)
  if (playing === -1) player.currentTime = at
}
async function record(i, fresh) {
  const row = { ...lines[i] }
  if (!row.text.trim()) throw Error('请填写第 ' + (i + 1) + ' 句台词。')
  if (fresh && row.take) row.seed = randomSeed()
  const card = $$('article')[i]
  card.classList.add('working')
  card.querySelector('.state').textContent = '正在配音…'
  try {
    const take = await api('take', { line: row })
    const seeds = row.variants || (row.take ? [lines[i].seed] : [])
    Object.assign(lines[i], take, { variants: [...new Set([...seeds, take.seed])].slice(-6) })
    variants(i)
    mark()
    total()
  } finally {
    card.classList.remove('working')
    updateStates()
  }
}
async function remake(i) {
  if (busy) return
  keepUndo()
  stopSound()
  lock(true)
  status('正在本机配第 ' + (i + 1) + ' 句…')
  try {
    await record(i, true)
    render()
    status('已生成第 ' + (i + 1) + ' 句。可以试听，或撤销回到上一版。')
  } catch (e) {
    error(e)
  } finally {
    lock(false)
  }
}
async function compose() {
  if (busy) return
  if (!title.value.trim()) {
    title.focus()
    return status('请填写项目名。', true)
  }
  stopSound()
  if (!$('#target').reportValidity()) return
  if (settings().precise) {
    lock(true)
    try {
      const r = await api('segment', { title: title.value, lines })
      if (r.lines.length !== lines.length) {
        if (
          !confirm(
            '精准字幕会将长句拆成 ' + r.lines.length + ' 条录音，拆开的句子需重新生成。继续吗？',
          )
        )
          return
        keepUndo()
        lines = r.lines
        mark()
        render()
      }
    } catch (e) {
      error(e)
      return
    } finally {
      lock(false)
    }
  }
  halt = false
  const missing = lines.map((r, i) => (r.take ? -1 : i)).filter((i) => i >= 0)
  lock(true, missing.length > 0)
  try {
    for (let n = 0; n < missing.length; n++) {
      const i = missing[n]
      status(
        '正在配第 ' +
          (i + 1) +
          ' 句 · ' +
          (n + 1) +
          ' / ' +
          missing.length +
          '，首次使用需加载模型。',
      )
      await record(i, false)
      if (halt) {
        status('已暂停。再次点击可从未完成的句子继续。')
        return
      }
    }
    $('#halt').hidden = true
    status('正在合成音轨和字幕…')
    const project = await api('export', { title: title.value, lines, ...settings() })
    active = project.id
    window.history.replaceState(null, '', '#' + active)
    modified = false
    $('#undo').hidden = true
    showMaster(active, project.duration)
    model.history.unshift({ ...project, saved: Date.now() / 1000 })
    renderHistory()
    status('已导出到本地工程 ' + active + '，时长 ' + project.duration + ' 秒，可下载剪辑包。')
    $('#master').scrollIntoView({ block: 'nearest' })
  } catch (e) {
    error(e)
  } finally {
    lock(false)
  }
}
$('#undo').onclick = async () => {
  if (!undoState || busy) return
  const old = undoState
  undoState = null
  newWork(old.title, old.lines)
  applySettings(old)
  if (!old.modified && old.active) {
    try {
      await openProject(await api(old.active + '/project.json'), old.active)
    } catch (e) {
      error(e)
    }
  } else status('已撤销上次编辑。')
}
$('#add').onclick = () => insert(lines.length)
$('#make').onclick = compose
$('#halt').onclick = () => {
  halt = true
  $('#halt').disabled = true
  status('本句完成后暂停。')
}
let initialTitle
title.onfocus = () => {
  initialTitle = title.value
}
title.oninput = () => {
  if (initialTitle != null) {
    keepUndo(initialTitle)
    initialTitle = null
  }
  mark()
}
$('#newDialogue').onchange = () => {
  const multi = $('#newDialogue').checked
  $('#singleCast').hidden = multi
  $('#script').placeholder = multi
    ? 'yuzu：早上好！\npeach：今天去哪里？'
    : '粘贴文案，换行可以分句。'
  $('#newHint').classList.remove('error')
  $('#newHint').textContent = multi
    ? '每行使用「人物 ID：台词」。在人物音色中可以复制 ID。'
    : '自动推荐语气，分句后可逐句调整。最多 80 句。'
}
$('#new').onclick = async () => {
  if (!busy) {
    stopSound()
    sheet.showModal()
    const option = $('#newVoice').value
    try {
      const updated = await api('info')
      model = updated
      options($('#newVoice'), model.voices, model.voices[option] ? option : 'yuzu')
    } catch (e) {
      error(e)
    }
  }
}
$('#close').onclick = () => sheet.close()
$('#example').onclick = () => {
  $('#script').value = $('#newDialogue').checked
    ? 'yuzu：你听见树上的声音了吗？\npeach：是小松鼠，它在找松果呢！'
    : '咦？你有没有听见树上的声音？\n快看，一只小松鼠跳出来啦！\n悄悄告诉你，它在给冬天准备礼物呢。\n谢谢你，陪我走完今天的森林小径。'
  $('#newName').value = '森林里的声音'
}
$('#newScript').onsubmit = async (e) => {
  e.preventDefault()
  if (!canLeave()) return
  try {
    const r = await api('split', {
      script: $('#script').value,
      precise: $('#newPrecise').checked,
      dialogue: $('#newDialogue').checked,
      voice: $('#newDialogue').checked ? null : $('#newVoice').value,
    })
    newWork($('#newName').value.trim() || '未命名旁白', r.lines)
    $('#precise').checked = $('#newPrecise').checked
    sheet.close()
    status('已按台词推荐语气。你可以调整后再配音。')
  } catch (err) {
    $('#newHint').textContent = err.message
    $('#newHint').classList.add('error')
  }
}
$('#import').onclick = () => $('#file').click()
$('#file').onchange = async (e) => {
  const file = e.target.files[0]
  e.target.value = ''
  if (!file || !canLeave()) return
  try {
    if (file.size > 524288) throw Error('项目文件过大。')
    await openProject(JSON.parse(await file.text()))
  } catch {
    alert('请导入本机配音工具导出的项目 JSON 或保存的草稿。')
  }
}
$('#saveDraft').onclick = () => {
  if (!title.value.trim() || lines.some((l) => !l.text.trim()))
    return status('请补齐项目名和空白台词。', true)
  const a = create('a')
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify({ title: title.value, lines, ...settings() }, null, 2)], {
      type: 'application/json',
    }),
  )
  a.download = title.value + '-草稿.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  status('已保存草稿。可用「导入项目 JSON」恢复。')
}
document.addEventListener('click', (e) => {
  for (const el of $$('details[open]')) if (!el.contains(e.target)) el.open = false
})
window.onresize = () => $$('.words, .reading:not([hidden]) .spoken').forEach(grow)
window.onbeforeunload = (e) => {
  if (modified || busy) {
    e.preventDefault()
    e.returnValue = true
  }
}
async function init() {
  $('#new').disabled = true
  try {
    model = await api('info')
    if (model.workbench) {
      $('#home').textContent = '配音工作台'
      $('#people').hidden = false
      $('.logo').href = '/'
    }
    options($('#newVoice'), model.voices, 'yuzu')
    renderHistory()
    const requested = location.hash.slice(1)
    if (model.history.length || /^[a-f0-9]{16}$/.test(requested)) {
      const id = /^[a-f0-9]{16}$/.test(requested) ? requested : model.history[0].id
      await openProject(await api(id + '/project.json'), id)
    } else {
      $('#welcome').textContent = '点击「新建」，粘贴你的第一段文案。'
    }
  } catch (e) {
    $('#welcome').textContent = '请新建项目或点击左侧记录重新打开。'
    error(e)
  } finally {
    $('#new').disabled = false
  }
}
init()
