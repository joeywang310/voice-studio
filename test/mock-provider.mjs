// Preloaded only by the browser integration test. Never contact a provider.
import { readFileSync } from 'node:fs'
globalThis.fetch = async (url, options) => {
  if (
    url === 'https://api.siliconflow.cn/v1/audio/speech' &&
    options.headers.Authorization === 'Bearer fake-silicon'
  )
    return new Response(
      readFileSync(new URL('../audio/references/peach/warm.mp3', import.meta.url)),
    )
  return new Response('denied', { status: 403 })
}
