import { $, icon, avatar } from './studio-ui.js'

export const time = (s) =>
  String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(Math.floor(s % 60)).padStart(2, '0')
export const url = (item) => (item.engine === 'local' ? '/video/' : '/cloud/') + item.id + '/'
const fileName = (t) => t.replace(/[\\/:*?"<>|]/g, '_')

export function playback({ history, engines, label, restore, stopPreview, busy, notify }) {
  const audio = $('audio')
  let current,
    expanded = false,
    peaks = []
  $('findTrack').oninput = renderHistory
  audio.onloadedmetadata = () => {
    if (Number.isFinite(audio.duration))
      $('duration').textContent = time(Math.round(audio.duration))
  }
  function makeLink(item, file, caption) {
    const a = document.createElement('a')
    a.href = url(item) + file
    a.download = fileName(item.title) + '.' + file.split('.').at(-1)
    a.textContent = caption
    return a
  }
  function renderHistory() {
    const items = history()
    const q = $('findTrack').value.trim().toLowerCase()
    const rows = q
      ? items.filter((r) =>
          [r.title, ...r.voices, ...r.voices.map(label)].join(' ').toLowerCase().includes(q),
        )
      : items
    $('historyCount').textContent = items.length || ''
    $('historyFilter').hidden = items.length === 0
    $('list').classList.toggle('noMatch', !!q)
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
        action.setAttribute('aria-label', action.title + ' ' + r.title)
        action.onclick = title.onclick
        const who = document.createElement('span')
        who.className = 'speaker'
        who.innerHTML = avatar(r.voice)
        who.append(label(r.voice) + (r.voices.length > 1 ? ' +' + (r.voices.length - 1) : ''))
        who.title = r.voices.map(label).join('、')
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
        reuse.disabled = busy()
        const down = makeLink(r, 'voice.mp3', '')
        down.title = '下载 MP3'
        down.setAttribute('aria-label', down.title)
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
      ctx.fillStyle = i / n < ratio ? '#fbfbff' : peaks.length ? '#aaa5fa' : '#7674aa'
      ctx.beginPath()
      ctx.roundRect((i * w) / n, (h - size) / 2, 2.5, size, 1.25)
      ctx.fill()
    }
  }
  new ResizeObserver(draw).observe(canvas)
  async function waveform(item) {
    try {
      if (item.duration > 900) return
      const data = await (await fetch(item.sample || url(item) + 'voice.mp3')).arrayBuffer()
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
      $('editTake').hidden = !item || item.sample || item.engine !== 'local'
      if (!$('editTake').hidden) $('editTake').href = '/video#' + item.id
      $('details').textContent = item
        ? item.sample
          ? '人物样音 · 本地试听'
          : item.voices.map(label).join('、') +
            '  ·  ' +
            engines[item.engine][0] +
            '  ·  ' +
            (item.engine === 'local' ? '本地生成' : '云端生成')
        : '生成配音后，在这里试听和下载'
      $('toggle').disabled = $('download').disabled = $('position').disabled = !item
      $('elapsed').textContent = '00:00'
      $('duration').textContent = time(Math.round(item?.duration || 0))
      $('position').value = 0
      $('download').hidden = !!item?.sample || !item
      if (!item) return
      if (item.sample) {
        audio.src = item.sample
        waveform(item)
        return
      }
      const links = [
        makeLink(item, 'voice.mp3', 'MP3 音频'),
        makeLink(item, 'voice.wav', 'WAV 音频'),
      ]
      if (item.engine === 'local')
        links.push(
          makeLink(item, 'captions.srt', 'SRT 字幕'),
          makeLink(item, 'video.zip', '完整剪辑包'),
          makeLink(item, 'project.json', '工程 JSON'),
        )
      $('menu').replaceChildren(...links)
      audio.src = url(item) + 'voice.mp3'
      waveform(item)
    }
    if (play) toggle()
  }
  async function toggle() {
    stopPreview()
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
  })
  return {
    pick,
    draw,
    renderHistory,
    stop: () => audio.pause(),
    sample: (voice) => {
      if (!current || current.sample)
        pick({
          id: 'sample-' + voice,
          voice,
          title: label(voice) + ' · 样音',
          sample: '/sample/' + voice,
          engine: 'local',
        })
    },
  }
}
