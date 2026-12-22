'use strict'
const $ = (id) => document.getElementById(id)
const icon = (name, cls = '') =>
  '<svg aria-hidden="true" class="' + cls + '"><use href="#' + name + '"/></svg>'
const voices = {
  peach: ['甜美桃子', '中文 · 模拟', '#ffd9df', '#934057', '#fa93a0', '#ffc9ae'],
  yuzu: ['小柚', '中文 · 原创', '#ffedbd', '#60362b', '#f4a52c', '#ffd3ab'],
  shenlin: ['沈林', '中文 · 人物', '#ceeadd', '#323643', '#3b9280', '#f3b28b'],
  dacey: ['Dacey', '美式英语', '#d6e7ff', '#533333', '#6089db', '#f6b190'],
  claire: ['Claire', '温柔女声', '#dbebff', '#593249', '#90aaff', '#ffcbab'],
  diana: ['Diana', '欢快女声', '#ffeead', '#54291a', '#f3b830', '#ffbd86'],
  bella: ['Bella', '激情女声', '#ffcde8', '#483143', '#de79ae', '#fbc29e'],
  alex: ['Alex', '男声', '#e1dafc', '#292131', '#8b71f5', '#f5b791'],
}

const portraitColors = [
  ['#dfecff', '#32416b', '#6595d4', '#f1bb8b'],
  ['#e4f7ec', '#333645', '#418f81', '#efb388'],
  ['#ffe7cb', '#643d32', '#ce7952', '#fac29c'],
  ['#e8e2ff', '#3c3053', '#8873c4', '#ecc2a1'],
  ['#ffdeea', '#492b35', '#c66183', '#ffcaa4'],
  ['#d5f2f4', '#354459', '#398f9e', '#ffd0a7'],
  ['#f6efc8', '#52382d', '#b0912c', '#f4be99'],
  ['#fbe0d8', '#803c2e', '#c76546', '#f8c69c'],
]
const portraitIndex = (id) =>
  Array.from(id).reduce((n, c) => (Math.imul(31, n) + c.codePointAt(0)) >>> 0, 0)
let toastTimer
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
  if (r.ok && r.headers.get('Content-Type') === 'application/zip') return r.blob()
  const data = await r.json().catch(() => ({ error: '服务响应异常，请检查启动窗口。' }))
  if (!r.ok || data.error) throw Error(data.error || '操作失败')
  return data
}
// Geometric portraits drawn here so the picker works without external assets.
function avatar(id) {
  const index = portraitIndex(id)
  const custom = !Object.hasOwn(voices, id)
  const [bg, hair, accent, skin] = custom
    ? portraitColors[index % portraitColors.length]
    : voices[id].slice(2)
  const style = custom ? (index >>> 3) % 4 : null
  const blond = id === 'dacey' || style === 3,
    bun = id === 'yuzu' || id === 'diana' || style === 2,
    short = id === 'alex' || id === 'shenlin' || style === 1
  const color = blond ? '#c57936' : hair
  return `<svg class="avatar" viewBox="0 0 64 64" aria-hidden="true">
 <circle cx="32" cy="32" r="32" fill="${bg}"/>
 <g fill="${color}">${bun ? '<circle cx="31" cy="12" r="10"/>' : ''}
 <path d="M13 33Q12 11 32 10Q52 10 51 34L${short ? '48 38H16' : '54 50Q32 61 10 50'}Z"/></g>
 <path d="M13 57Q15 48 32 47Q49 48 51 57Q33 71 13 57" fill="${accent}"/>
 <rect x="28" y="40" width="8" height="13" rx="4" fill="${skin}"/>
 <rect x="16" y="15" width="32" height="33" rx="15" fill="${skin}"/>
 <path fill="${color}" d="${short ? 'M13 34Q9 10 28 9Q38 6 51 17L54 22 49 34 45 22 40 25 33 20 23 25 17 24Z' : blond ? 'M13 38Q11 10 32 10Q51 9 50 37Q44 28 40 19Q34 29 17 29Z' : bun ? 'M14 35Q11 13 33 12Q53 13 50 36Q44 31 40 23Q35 28 24 28L25 24Q20 30 15 31Z' : 'M14 36Q10 10 32 11Q53 10 50 36L46 28Q35 28 27 20Q26 26 18 29Z'}"/>
 <g fill="#44232c"><ellipse cx="25" cy="33" rx="1.55" ry="2.25"/><ellipse cx="39" cy="33" rx="1.55" ry="2.25"/></g>
 <path d="M29 39q3 3 6 0" fill="none" stroke="#a54b45" stroke-width="1.5"/>
 <g fill="#f28177" opacity=".56"><ellipse cx="22" cy="37" rx="3" ry="1.7"/><ellipse cx="42" cy="37" rx="3" ry="1.7"/></g>
 <path d="M12 34C6 2 57 1 52 34" fill="none" stroke="${accent}" stroke-width="4"/>
 <g fill="${accent}" stroke="#fff" stroke-width="1.6"><rect x="8" y="29" width="9" height="14" rx="4"/><rect x="47" y="29" width="9" height="14" rx="4"/></g></svg>`
}

function node(tag, cls, text) {
  const el = document.createElement(tag)
  if (cls) el.className = cls
  if (text != null) el.textContent = text
  return el
}

function copyButton(value, caption = '复制') {
  const button = node('button', 'copy')
  button.type = 'button'
  button.innerHTML = icon('copy')
  button.title = caption
  button.setAttribute('aria-label', caption)
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(value)
      button.innerHTML = icon('check')
      setTimeout(() => (button.innerHTML = icon('copy')), 1500)
    } catch {
      button.title = '请选中内容后手动复制'
    }
  }
  return button
}

function command(container, caption, value) {
  const block = node('div', 'command')
  block.append(
    node('span', 'fine', caption),
    node('code', '', value),
    copyButton(value, '复制命令'),
  )
  container.append(block)
}

export { $, avatar, command, copyButton, icon, node, notify, request, voices }
