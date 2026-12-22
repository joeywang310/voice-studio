import { setTimeout as delay } from 'node:timers/promises'

export const RETRY_MS = 10_000
export class TemporaryError extends Error {}
const permanent =
  /quota (?:exhausted|insufficient)|insufficient (?:funds|balance|quota)|not granted|unauthorized|forbidden|额度不足|额度耗尽|欠费|无权限|未授权/i
export function serviceError(message, status) {
  if (
    !permanent.test(message) &&
    (status === 408 ||
      status === 429 ||
      (status >= 500 && status <= 599) ||
      (status >= 55000000 && status < 56000000) ||
      /rate limit|concurrency limit|too many requests|并发超限/i.test(message))
  )
    return new TemporaryError(message)
  return new Error(message)
}
export async function withRetry(operation, { sleep = delay, log = console.warn } = {}) {
  for (let attempt = 0; ; attempt++) {
    try {
      return await operation()
    } catch (e) {
      const network = e.name === 'TimeoutError' || (e instanceof TypeError && !!e.cause)
      if (attempt >= 2 || !(network || e instanceof TemporaryError)) throw e
      log('临时错误，10 秒后重试（' + (attempt + 1) + '/2）')
      await sleep(RETRY_MS)
    }
  }
}
