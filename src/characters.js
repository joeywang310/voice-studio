import { $, avatar, copyButton, icon, node, notify, request } from './studio-ui.js'
import { base64, readClip, recorder } from './recording.js'

const kinds = {
  builtin: '预设音色',
  trained: '多段训练',
  reference: '参考录音',
  design: '文字设计',
}
const lang = (item) => (item.lang === 'english' ? '英语' : '中文')
const minutes = (seconds) => seconds.toFixed(1) + ' 秒'
const tabs = [...document.querySelectorAll('[data-mode]')]
const example = {
  chinese: [
    '普通话成年女声，咬字清晰，温暖柔和，像在深夜电台讲故事。',
    '月亮升上树梢，风把远方的声音送到了窗前。',
  ],
  english: [
    'A warm, calm narrator with a gentle American accent and clear diction.',
    'The sea was quiet, and a little boat was coming home.',
  ],
}

function playSample(src, player, stop) {
  if (!player.paused && player.src === new URL(src, location.href).href) return player.pause()
  stop()
  player.src = src
  player.play().catch((e) => {
    if (e.name !== 'AbortError') notify('这段音频暂时无法播放。')
  })
}

function smallButton(symbol, title, fn) {
  const b = node('button', 'square')
  b.type = 'button'
  b.title = title
  b.setAttribute('aria-label', title)
  b.innerHTML = icon(symbol)
  b.onclick = fn
  return b
}

function quality(report) {
  const box = $('report')
  box.hidden = !report
  box.replaceChildren()
  if (!report) return
  const head = node('div', 'bar')
  head.append(
    node('strong', '', '训练结果'),
    node('span', 'fine', report.clips.length + ' 段录音 · 选用第 ' + report.bestEpoch + ' 轮'),
  )
  const figure = node('div', 'bar metrics')
  const chart = node('div', 'chart')
  const scores = [report.before, ...report.validationLoss.slice(1)]
  const min = Math.min(...scores) * 0.97
  const range = Math.max(...scores) - min || 1
  scores.forEach((value, i) => {
    const bar = node('i', i === report.bestEpoch ? 'best' : '')
    bar.title = (i === 0 ? '参考录音' : '第 ' + i + ' 轮') + ' · ' + value.toFixed(4)
    bar.style.height = 18 + ((value - min) / range) * 82 + '%'
    chart.append(bar)
  })
  figure.append(
    node('span', 'fine', '验证损失'),
    node('strong', '', report.before.toFixed(3) + ' → ' + report.after.toFixed(3)),
    chart,
  )
  box.append(
    head,
    figure,
    node(
      'span',
      'fine',
      report.after >= report.before
        ? '验证损失未降低，建议比较后再决定是否使用训练参数。'
        : '验证损失越低，预测误差越小。请试听判断音色。',
    ),
  )
}

export function initLibrary({ getInfo, refresh, use, stopAudio, canRun, updateBusy }) {
  let selected,
    auditioning = false,
    playingClip = null,
    mode = 'trained'
  let clips = [],
    recording = false,
    processing = false,
    submitted = false
  let task = null,
    timer,
    pendingForm = false
  const player = new Audio()
  const form = $('characterForm')
  const creator = $('creator')
  const sourceName = (item) =>
    item.kind === 'builtin' ? (item.id === 'yuzu' ? '原创' : '模拟') : kinds[item.kind]
  const current = () => getInfo().items.find((p) => p.id === selected)
  const maxLength = () => (mode === 'trained' ? 15 : 30)

  function stop() {
    player.pause()
    playingClip = null
    document.querySelectorAll('#comparisons audio').forEach((el) => el.pause())
  }

  function stopAll() {
    stop()
    stopAudio()
  }

  function showCatalog() {
    const info = getInfo()
    const q = $('findVoice').value.trim().toLowerCase()
    const filter = $('filterKind').value
    const matches = info.items.filter(
      (item) =>
        (!filter || item.kind === filter) && (item.id + ' ' + item.name).toLowerCase().includes(q),
    )
    $('voiceCount').textContent = info.items.length
    $('profileErrors').hidden = !info.errors.length
    $('profileErrors').textContent = info.errors.join(' ')
    $('catalog').replaceChildren(
      ...matches.map((item) => {
        const row = node('div', 'personRow' + (item.id === selected ? ' selected' : ''))
        const choose = node('button', 'choose')
        choose.innerHTML = avatar(item.id)
        choose.setAttribute('aria-pressed', item.id === selected)
        const name = node('span', 'personName')
        name.append(node('strong', '', item.name), node('small', '', item.id))
        choose.append(name, node('span', 'badge', sourceName(item)), node('small', '', lang(item)))
        choose.onclick = () => select(item.id, true)
        const active = !player.paused && player.src.endsWith('/sample/' + item.id)
        const listen = smallButton(
          active ? 'pause' : 'play',
          (active ? '暂停' : '试听') + item.name,
          () => playSample('/sample/' + item.id, player, stopAll),
        )
        listen.classList.add('round')
        row.append(choose, listen)
        return row
      }),
    )
    if (!matches.length) $('catalog').append(node('div', 'noResults', '没有匹配的人物'))
    const playing = !player.paused && player.src.endsWith('/sample/' + selected)
    $('listenPerson').innerHTML = playing
      ? icon('pause') + '暂停试听'
      : icon('headphones') + '试听样音'
  }

  function select(id, scroll = false) {
    if (selected !== id) {
      stop()
      $('comparisons').replaceChildren()
      $('tryStatus').textContent = ''
      selected = id
      $('tryText').value =
        current()?.lang === 'english'
          ? 'The morning light has just reached the top of the hill.'
          : '沿着小路往前走，就能听见山谷里的回声。'
    }
    const item = current()
    if (!item) return
    showCatalog()
    const header = node('div', 'personTop')
    header.innerHTML = avatar(id)
    const name = node('div', 'personInfo')
    const label = node('div', 'bar')
    label.append(
      node('h2', '', item.name),
      node('span', 'badge', lang(item) + ' · ' + sourceName(item)),
    )
    const tag = node('div', 'bar')
    tag.append(node('code', '', id), copyButton(id, '复制人物 ID'))
    name.append(label, tag)
    header.append(name)
    const sample = node('a', 'square')
    sample.href = '/sample/' + id
    sample.download = id + '-sample.wav'
    sample.title = '下载参考样音'
    sample.setAttribute('aria-label', sample.title)
    sample.innerHTML = icon('down')
    header.append(sample)
    $('person').replaceChildren(header)
    if (item.text) $('person').append(node('p', 'sampleText', '“' + item.text + '”'))
    if (item.quality?.warnings?.length)
      $('person').append(node('p', 'warning', item.quality.warnings.join(' · ')))
    $('pack').hidden = item.kind === 'builtin'
    $('pack').href = '/desk/pack/' + id + '.zip'
    $('pack').download = id + '.zip'
    quality(item.training)
    $('listenPerson').onclick = () => playSample('/sample/' + id, player, stopAll)
    $('usePerson').onclick = () => {
      stop()
      use(id)
    }
    $('tryHeading').textContent = item.training ? '同句对比' : '台词试音'
    if (!auditioning)
      $('tryVoice').innerHTML = icon('wave') + (item.training ? '生成训练前后对比' : '生成试音')
    $('tryVoice').disabled = !getInfo().local || auditioning
    if (!getInfo().local) $('tryStatus').textContent = '配音需要先安装 Base 模型。'
    if (scroll && innerWidth < 800)
      $('profile').scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  player.onplay = player.onpause = () => {
    showCatalog()
    for (const [i, b] of document.querySelectorAll('.playClip').entries())
      b.innerHTML = icon(playingClip === clips[i] && !player.paused ? 'pause' : 'play')
  }
  $('findVoice').oninput = $('filterKind').onchange = showCatalog
  $('tryText').oninput = () => {
    $('comparisons').replaceChildren()
    $('tryStatus').textContent = ''
  }
  $('tryVoice').onclick = async () => {
    const item = current()
    const text = $('tryText').value.trim()
    if (!canRun() || auditioning) return notify('请等当前本地任务结束。')
    if (!text || /[\r\n]/.test(text)) return notify('请输入一行试音台词。')
    stopAll()
    $('comparisons').replaceChildren()
    auditioning = true
    $('tryVoice').disabled = $('tryText').disabled = true
    updateBusy()
    try {
      for (const ref of item.training ? [true, false] : [false]) {
        if (selected !== item.id) break
        const caption = item.training ? (ref ? 'A · 仅参考录音' : 'B · 训练后') : '试音结果'
        $('tryStatus').textContent = '正在本机生成' + caption + '…'
        const result = await request('/video/take', {
          line: { voice: item.id, text, seed: 42, referenceOnly: ref },
        })
        if (selected !== item.id) break
        const row = node('div', 'compareRow')
        const audio = node('audio')
        audio.controls = true
        audio.src = '/video/takes/' + result.take + '.wav'
        audio.onplay = () => {
          player.pause()
          document.querySelectorAll('#comparisons audio').forEach((el) => {
            if (el !== audio) el.pause()
          })
        }
        row.append(node('strong', '', caption), audio)
        $('comparisons').append(row)
      }
      if (selected === item.id)
        $('tryStatus').textContent = item.training
          ? '两版使用相同台词、自然语气和种子 42。'
          : '试音已缓存，可直接播放。'
    } catch (e) {
      $('tryStatus').textContent = e.message
    } finally {
      auditioning = false
      $('tryText').disabled = false
      select(selected)
      updateBusy()
    }
  }

  function message(value = '', success = false) {
    $('creatorStatus').hidden = !value
    $('creatorStatus').textContent = value
    $('creatorStatus').classList.toggle('success', success)
  }
  function freeze() {
    const busy = processing || recording || submitted
    for (const control of form.querySelectorAll(
      'input,select,textarea,button:not(#closeCreator,#back)',
    ))
      control.disabled = busy
    $('record').disabled = processing || submitted
    $('epochs').disabled = busy || mode !== 'trained'
    for (const el of $('designForm').querySelectorAll('input,textarea'))
      el.disabled = busy || mode !== 'design'
    $('submitVoice').disabled =
      busy || (mode === 'trained' && !getInfo().local) || (mode === 'design' && !getInfo().design)
    $('demoSet').disabled = busy || clips.length > 0
  }

  function discard() {
    stop()
    for (const clip of clips) URL.revokeObjectURL(clip.url)
    clips = []
    renderClips()
  }

  function renderClips() {
    const multi = mode === 'trained'
    $('clipCount').textContent = multi ? clips.length + ' / 24' : ''
    $('clipTools').hidden = !clips.length || !multi
    $('drop').hidden = clips.length >= (multi ? 24 : 1)
    $('clipList').replaceChildren(
      ...clips.map((clip, i) => {
        const row = node('div', 'clip')
        const line = node('div', 'bar')
        const play = smallButton('play', '试听第 ' + (i + 1) + ' 段', () => {
          playSample(clip.url, player, stopAll)
          playingClip = clip
        })
        play.classList.add('playClip', 'round')
        const file = node('span', 'filename', clip.name)
        file.title = clip.name
        const role = !multi || i === 0 ? '参考' : i === clips.length - 1 ? '验证' : '训练'
        line.append(play, node('small', 'badge', role), file)
        const meter = node('span', 'meter')
        for (const peak of clip.peaks) {
          const mark = node('i')
          mark.style.height = Math.max(7, Math.sqrt(peak) * 100) + '%'
          meter.append(mark)
        }
        line.append(meter, node('span', 'fine', minutes(clip.seconds)))
        if (clip.warning) line.append(node('small', 'warning', clip.warning))
        if (multi && i)
          line.append(
            smallButton('up', '上移一段', () => {
              ;[clips[i - 1], clips[i]] = [clips[i], clips[i - 1]]
              stop()
              renderClips()
            }),
          )
        line.append(
          smallButton('close', '移除第 ' + (i + 1) + ' 段', () => {
            stop()
            URL.revokeObjectURL(clip.url)
            clips.splice(i, 1)
            renderClips()
          }),
        )
        const transcript = node('input', 'transcript')
        transcript.placeholder = '填写这段录音中说的原话'
        transcript.setAttribute('aria-label', '第 ' + (i + 1) + ' 段原文')
        transcript.required = mode !== 'design'
        transcript.maxLength = 480
        transcript.value = clip.text
        transcript.oninput = () => (clip.text = transcript.value)
        row.append(line, transcript)
        return row
      }),
    )
    freeze()
  }

  async function readFiles(files, isDemo = false) {
    if (processing || submitted || !creator.open) return
    message()
    const max = mode === 'trained' ? 24 : 1
    if (clips.length + files.length > max) return message('最多可添加 ' + max + ' 段录音。')
    processing = true
    freeze()
    const added = []
    try {
      const zipped = files.some((file) => /\.zip$/i.test(file.name))
      if (zipped) {
        if (mode !== 'trained' || files.length !== 1 || clips.length)
          throw Error('请在空的多段训练列表中单独选择一个训练集 ZIP。')
        if (files[0].size > 18 * 1024 * 1024) throw Error('训练集 ZIP 不能超过 18 MB。')
        const bundle = base64(new Uint8Array(await files[0].arrayBuffer()))
        const set = await request('/desk/dataset/import', { bundle })
        files = set.clips.map((row, index) => ({
          text: row.text,
          name: String(index + 1).padStart(2, '0') + '.wav',
          blob: new Blob([Uint8Array.from(atob(row.audio), (c) => c.charCodeAt(0))], {
            type: 'audio/wav',
          }),
        }))
      }
      for (const file of files) {
        const blob = isDemo
          ? await (await fetch('/desk/example/' + file.id + '.wav')).blob()
          : zipped
            ? file.blob
            : file
        const clip = await readClip(
          blob,
          maxLength(),
          isDemo ? file.id + '.wav' : file.name || '麦克风录音 ' + (clips.length + 1),
          isDemo || zipped ? file.text : '',
        )
        if ([...clips, ...added].some((c) => c.audio === clip.audio)) {
          URL.revokeObjectURL(clip.url)
          throw Error('发现重复录音，请检查「' + clip.name + '」。')
        }
        added.push(clip)
      }
      clips.push(...added)
    } catch (e) {
      for (const clip of added) URL.revokeObjectURL(clip.url)
      message(e.message)
    } finally {
      processing = false
      renderClips()
    }
  }

  const clipRows = () => clips.map((c) => ({ text: c.text.trim(), audio: c.audio }))
  $('saveDataset').onclick = async () => {
    if (clips.length < 3) return message('训练集需要至少 3 段不同录音。')
    if (clips.some((c) => !c.text.trim())) return message('请为每段录音补全台词后再导出。')
    processing = true
    freeze()
    message()
    try {
      const data = await request('/desk/dataset/export', { clips: clipRows() })
      const link = node('a')
      link.href = URL.createObjectURL(data)
      const id = $('personId').value.trim()
      link.download = (/^[a-z][a-z0-9_-]{0,39}$/.test(id) ? id : 'voice') + '-dataset.zip'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 30000)
      message('已请求下载训练集，内含所有录音与台词，请妥善保管。', true)
    } catch (e) {
      message(e.message)
    } finally {
      processing = false
      freeze()
    }
  }

  const mic = recorder({
    tick: (elapsed, limit) => {
      $('record').innerHTML = icon('stop') + '停止录制 ' + elapsed.toFixed(1) + ' / ' + limit + 's'
    },
    onChange: (active) => {
      recording = active
      freeze()
      $('record').classList.toggle('recording', active)
      $('record').innerHTML = active ? icon('stop') + '停止录制' : icon('mic') + '麦克风录制'
    },
    accept: (blob) => readFiles([blob]),
    error: message,
  })
  $('record').onclick = () => {
    message()
    if (recording) mic.stop()
    else {
      stopAll()
      mic.start(maxLength())
    }
  }
  $('browse').onclick = () => $('recordings').click()
  $('recordings').onchange = (e) => {
    readFiles(Array.from(e.target.files))
    e.target.value = ''
  }
  $('drop').ondragover = (e) => {
    e.preventDefault()
    $('drop').classList.add('hover')
  }
  $('drop').ondragleave = () => $('drop').classList.remove('hover')
  $('drop').ondrop = (e) => {
    e.preventDefault()
    $('drop').classList.remove('hover')
    if (!recording) readFiles(Array.from(e.dataTransfer.files))
  }
  $('demoSet').onclick = async () => {
    try {
      const { clips: demo } = await request('/desk/example')
      if (!creator.open || mode !== 'trained' || clips.length) return
      $('language').value = 'chinese'
      if (!$('personName').value) $('personName').value = '小柚试练'
      if (!$('personId').value) {
        let id = 'yuzu-demo'
        for (let n = 2; Object.hasOwn(getInfo().voices, id); n++) id = 'yuzu-demo-' + n
        $('personId').value = id
      }
      await readFiles(demo, true)
    } catch (e) {
      message(e.message)
    }
  }
  $('transcripts').onclick = () => $('transcriptFile').click()
  $('transcriptFile').onchange = async (e) => {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    if (file.size > 64000) return message('台词文件过大。')
    const lines = (await file.text())
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean)
    if (lines.length !== clips.length || lines.some((s) => [...s].length > 480))
      return message('请提供 ' + clips.length + ' 行台词，每行不超过 480 字。')
    if (clips.some((c) => c.text) && !confirm('替换现有台词？')) return
    clips.forEach((clip, i) => (clip.text = lines[i]))
    renderClips()
    message()
  }
  $('removeClips').onclick = () => {
    if (confirm('移除本次添加的所有录音和台词？')) discard()
  }

  $('openBundle').onclick = () => {
    $('bundleForm').reset()
    $('bundleError').textContent = ''
    $('importBundle').showModal()
  }
  $('bundleForm').onsubmit = async (e) => {
    e.preventDefault()
    const file = $('bundleFile').files[0]
    const submit = e.submitter
    submit.disabled = true
    $('bundleError').textContent = ''
    try {
      if (!file || file.size > 13 * 1024 * 1024) throw Error('请选择不超过 13 MB 的人物包。')
      const result = await request('/desk/unpack', {
        id: $('bundleId').value.trim(),
        name: $('bundleName').value.trim(),
        bundle: base64(new Uint8Array(await file.arrayBuffer())),
      })
      await refresh()
      $('findVoice').value = $('filterKind').value = ''
      select(result.id, true)
      $('importBundle').close()
      notify('人物已导入')
    } catch (e) {
      $('bundleError').textContent = e.message
    } finally {
      submit.disabled = false
    }
  }

  function method(next) {
    if (mode !== next && clips.length) {
      if (!confirm('切换方式会移除本次添加的录音和台词。继续吗？')) return
      discard()
    }
    mode = next
    const multi = mode === 'trained'
    const design = mode === 'design'
    for (const tab of tabs) tab.setAttribute('aria-pressed', tab.dataset.mode === mode)
    $('uploads').hidden = design
    $('designForm').hidden = !design
    $('instruction').required = $('designText').required = $('designSeed').required = design
    $('clipHeading').textContent = multi ? '训练录音' : '参考录音'
    $('clipHelp').textContent = multi
      ? '同一人物的 3–24 段录音，每段 0.5–15 秒。首段作为配音参考，末段用于验证，中间各段参与训练。'
      : '选择一段清晰的单人录音，长度 0.5–30 秒。之后配音直接使用这段参考音。'
    $('recordings').multiple = multi
    $('recordings').accept = 'audio/*,.wav,.mp3,.flac,.m4a' + (multi ? ',.zip' : '')
    $('dropInfo').textContent = multi
      ? '可拖入音频或本工作台导出的训练集 ZIP'
      : '也可拖入 WAV、MP3 等浏览器支持的音频'
    $('epochsRow').hidden = $('demoSet').hidden = !multi
    $('consent').textContent = design
      ? '使用本机 VoiceDesign 生成样音并存为人物。'
      : multi
        ? '仅使用本人或已获授权的录音。需要保留全部录音时，请在训练前导出训练集。'
        : '仅使用本人或已获授权的录音。人物与参考音保存在本机。'
    $('submitVoice').innerHTML =
      icon(multi ? 'wave' : design ? 'shine' : 'check') +
      (multi ? '开始训练' : design ? '设计并保存' : '保存人物')
    message(
      multi && !getInfo().local
        ? '未检测到 Base 模型，请先运行 .venv/bin/python restore_model.py'
        : design && !getInfo().design
          ? '请先运行 .venv/bin/python restore_model.py --design 安装文字设计模型。'
          : '',
    )
    renderClips()
  }

  function designDefaults() {
    const preset = example[$('language').value]
    for (const [i, id] of ['instruction', 'designText'].entries()) {
      const input = $(id)
      if (!input.value || Object.values(example).some((item) => item[i] === input.value))
        input.value = preset[i]
    }
  }
  $('language').onchange = designDefaults
  $('shuffle').onclick = () => {
    $('designSeed').value = crypto.getRandomValues(new Uint32Array(1))[0] >>> 1
  }
  for (const tab of tabs) tab.onclick = () => method(tab.dataset.mode)
  function open() {
    if (!canRun() || auditioning) return notify('请等当前本地任务完成后再创建。')
    stopAll()
    method(mode)
    designDefaults()
    creator.showModal()
    $('personName').focus()
  }
  $('createVoice').onclick = $('newVoice').onclick = open
  $('closeCreator').onclick = $('back').onclick = () => creator.close()
  creator.onclose = () => {
    if (recording) mic.stop(true)
    stop()
  }

  function showJob(state) {
    task = state
    const active = task.status === 'running'
    $('job').hidden = false
    $('job').classList.toggle('failed', task.status === 'failed')
    $('cancelJob').hidden = $('jobProgress').hidden = !active
    $('cancelJob').disabled = !!task.stopping || task.stage === 'save'
    $('showJob').hidden = task.status !== 'done'
    $('hideJob').hidden = active
    $('voicesTab').classList.toggle('running', active)
    const counter = task.current + ' / ' + task.total
    const status = {
      check: '检查录音与台词',
      encode: '提取音色特征 ' + counter,
      load: '加载千问 Base',
      design: '正在设计样音',
      train: '第 ' + counter + ' 轮 · 样本 ' + task.part + ' / ' + task.parts,
      validate:
        task.current === 0
          ? '计算初始验证损失'
          : '第 ' + counter + ' 轮 · 验证损失 ' + task.loss?.toFixed(3),
      save: '正在保存人物',
    }
    const summary = {
      done: '人物已保存，可使用新台词试音。',
      failed: task.error,
      cancelled: '已取消，未创建人物。',
    }
    $('jobText').textContent =
      task.name +
      ' · ' +
      (active ? (task.stopping ? '正在停止…' : status[task.stage]) : summary[task.status])
    const progress = $('jobProgress')
    const fraction =
      task.stage === 'train'
        ? (task.current - 1 + (task.part - 1) / task.parts) / task.total
        : task.current / task.total
    if (['train', 'validate', 'encode'].includes(task.stage))
      progress.value = task.stage === 'encode' ? fraction * 0.2 : 0.2 + fraction * 0.8
    else progress.removeAttribute('value')
    updateBusy()
  }

  async function poll() {
    try {
      const state = await request('/desk/job')
      if (!state.task) throw Error('服务已重启，请检查人物列表。')
      showJob(state)
      if (state.status === 'running') {
        timer = setTimeout(poll, 700)
        return
      }
      if (state.status === 'done') {
        if (pendingForm) {
          discard()
          form.reset()
        }
        await refresh()
        $('findVoice').value = $('filterKind').value = ''
        select(state.id)
        if (pendingForm) location.hash = 'voices'
      } else if (pendingForm && state.status === 'failed' && !creator.open) {
        open()
        message(state.error)
      }
      pendingForm = false
    } catch (e) {
      $('jobText').textContent = '无法读取人物任务，正在重连… ' + e.message
      timer = setTimeout(poll, 2500)
    }
  }

  $('cancelJob').onclick = async () => {
    try {
      showJob(await request('/desk/cancel', { task: task.task }))
    } catch (e) {
      notify(e.message)
    }
  }
  $('hideJob').onclick = () => {
    $('job').hidden = true
  }
  $('showJob').onclick = () => {
    select(task.id)
    location.hash = 'voices'
    $('job').hidden = true
  }
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (submitted || processing || recording) return
    if (!canRun()) return message('请等待当前任务完成。')
    const person = {
      name: $('personName').value.trim(),
      id: $('personId').value.trim(),
      lang: $('language').value,
      kind: mode,
    }
    if (!person.name) return message('请填写人物名称。')
    if (Object.hasOwn(getInfo().voices, person.id)) return message('此 ID 已被使用，请换一个。')
    const rows = clipRows()
    if (mode === 'design')
      Object.assign(person, {
        design: $('instruction').value.trim(),
        text: $('designText').value.trim(),
        seed: Number($('designSeed').value),
      })
    else if (mode === 'reference') {
      if (rows.length !== 1) return message('请提供一段参考录音及其原文。')
      Object.assign(person, rows[0])
    } else {
      if (rows.length < 3)
        return message('训练至少需要 3 段不同录音，或切换到「参考录音」快速建档。')
      Object.assign(person, { clips: rows, epochs: Number($('epochs').value) })
    }
    stop()
    message()
    submitted = true
    freeze()
    try {
      const data = await request('/desk/characters', person)
      creator.close()
      pendingForm = true
      showJob(data)
      clearTimeout(timer)
      timer = setTimeout(poll, 250)
    } catch (e) {
      message(e.message)
    } finally {
      submitted = false
      freeze()
    }
  }
  function sync(prefer) {
    const info = getInfo()
    select(
      info.items.some((p) => p.id === prefer)
        ? prefer
        : info.items.some((p) => p.id === selected)
          ? selected
          : info.items[0]?.id,
    )
    if (info.job?.status === 'running' && info.job.task !== task?.task) {
      showJob(info.job)
      clearTimeout(timer)
      timer = setTimeout(poll, 350)
    }
  }
  window.addEventListener('pagehide', () => mic.stop(true))
  return { sync, stop, running: () => task?.status === 'running' || auditioning }
}
