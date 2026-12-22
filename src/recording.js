// Decode locally and send mono PCM to the loopback server. No uploaded filenames
// become server-side paths. A browser recorder may produce WebM, MP4 or Ogg.
const RATE = 24000

function pcmWave(samples) {
  const bytes = new ArrayBuffer(44 + samples.length * 2)
  const v = new DataView(bytes)
  const text = (offset, s) => [...s].forEach((c, i) => v.setUint8(offset + i, c.charCodeAt(0)))
  text(0, 'RIFF')
  v.setUint32(4, bytes.byteLength - 8, true)
  text(8, 'WAVEfmt ')
  v.setUint32(16, 16, true)
  v.setUint16(20, 1, true)
  v.setUint16(22, 1, true)
  v.setUint32(24, RATE, true)
  v.setUint32(28, RATE * 2, true)
  v.setUint16(32, 2, true)
  v.setUint16(34, 16, true)
  text(36, 'data')
  v.setUint32(40, samples.length * 2, true)
  for (let i = 0; i < samples.length; i++)
    v.setInt16(44 + i * 2, Math.max(-32768, Math.min(32767, Math.round(samples[i] * 32768))), true)
  return new Uint8Array(bytes)
}

export function base64(bytes) {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 8192)
    binary += String.fromCharCode(...bytes.subarray(i, i + 8192))
  return btoa(binary)
}

// Web Audio can rescale integer PCM on decode, changing the exact speaker
// features. Recognise the canonical WAV written by SoundFile and this recorder.
function originalPcm(buffer) {
  if (buffer.byteLength < 44) return null
  const v = new DataView(buffer)
  if (
    v.getUint32(0) !== 0x52494646 || // RIFF
    v.getUint32(8) !== 0x57415645 || // WAVE
    v.getUint32(12) !== 0x666d7420 || // fmt
    v.getUint32(16, true) !== 16 ||
    v.getUint16(20, true) !== 1 ||
    v.getUint16(22, true) !== 1 ||
    v.getUint32(24, true) !== RATE ||
    v.getUint16(34, true) !== 16 ||
    v.getUint32(36) !== 0x64617461 || // data
    v.getUint32(40, true) !== buffer.byteLength - 44 ||
    buffer.byteLength % 2
  )
    return null
  const frames = (buffer.byteLength - 44) / 2
  const x = new Float32Array(frames)
  for (let i = 0; i < frames; i++) x[i] = v.getInt16(44 + i * 2, true) / 32768
  return x
}

async function decode(buffer, name) {
  const pcm = originalPcm(buffer)
  if (pcm) return pcm
  const context = new OfflineAudioContext(1, 1, RATE)
  let audio
  try {
    audio = await context.decodeAudioData(buffer)
  } catch {
    throw Error('无法解码「' + name + '」，请换用 WAV 录音。')
  }
  if (audio.numberOfChannels > 2) throw Error('「' + name + '」请使用单声道或双声道录音。')
  const x = audio.getChannelData(0)
  if (audio.numberOfChannels === 2) {
    const right = audio.getChannelData(1)
    for (let i = 0; i < x.length; i++) x[i] = (x[i] + right[i]) / 2
  }
  return x
}

export async function readClip(file, max, name = file.name, text = '') {
  if (!file.size || file.size > 24 * 1024 * 1024) throw Error('请选择不超过 24 MB 的非空音频文件。')
  const x = await decode(await file.arrayBuffer(), name)
  const seconds = x.length / RATE
  if (seconds < 0.5 || seconds > max)
    throw Error('「' + name + '」请使用 0.5 至 ' + max + ' 秒的单声道或双声道录音。')
  const peaks = Array(64).fill(0)
  let power = 0,
    clipped = 0
  for (let i = 0; i < x.length; i++) {
    const pos = Math.floor((i * peaks.length) / x.length)
    const amplitude = Math.abs(x[i])
    peaks[pos] = Math.max(peaks[pos], amplitude)
    power += x[i] ** 2
    if (amplitude >= 0.999) clipped++
  }
  const rms = Math.sqrt(power / x.length)
  if (!Number.isFinite(rms) || rms < 0.0005 || Math.max(...peaks) < 0.005)
    throw Error('「' + name + '」几乎无声，请重新录制。')
  const warning = clipped / x.length > 0.001 ? '可能削波' : rms < 0.015 ? '音量偏低' : ''
  const wave = pcmWave(x)
  return {
    name,
    text,
    warning,
    peaks,
    seconds,
    audio: base64(wave),
    url: URL.createObjectURL(new Blob([wave], { type: 'audio/wav' })),
  }
}

export function recorder({ tick, accept, error, onChange }) {
  let source,
    timer,
    started,
    recording,
    discarded,
    pending = false
  function stop(discard = false) {
    discarded = discard
    if (recording && recording.state !== 'inactive') recording.stop()
    clearInterval(timer)
    source?.getTracks().forEach((track) => track.stop())
    source = null
  }
  async function start(limit) {
    if (source || pending) return
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
      return error('此浏览器不支持录音，请导入本地文件。')
    pending = true
    discarded = false
    onChange(true)
    try {
      source = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } })
      if (discarded) {
        stop(true)
        onChange(false)
        return
      }
      const chunks = []
      recording = new MediaRecorder(source)
      recording.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data)
      }
      recording.onstop = async () => {
        const mime = recording.mimeType
        recording = null
        stop(discarded)
        onChange(false)
        if (!discarded) await accept(new Blob(chunks, { type: mime }))
      }
      recording.onerror = () => {
        stop(true)
        error('麦克风录制失败，请重试。')
      }
      recording.start()
      started = performance.now()
      timer = setInterval(() => {
        const elapsed = (performance.now() - started) / 1000
        tick(elapsed, limit)
        if (elapsed >= limit - 0.35) stop()
      }, 100)
    } catch {
      stop(true)
      onChange(false)
      error('无法使用麦克风，请检查录音权限或选择文件。')
    } finally {
      pending = false
    }
  }
  return { start, stop }
}
