import { getToken } from '@/utils/auth'

const gateway = import.meta.env.VITE_APP_BASE_API || ''

export async function clinicRequest(path, options = {}) {
  const response = await fetch(gateway + '/clinic' + path, {
    ...options,
    headers: {
      Authorization: 'Bearer ' + getToken(),
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers
    }
  })
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}))
    throw new Error(failure.message || failure.msg || '服务暂不可用，请重新登录或稍后重试。')
  }
  return response
}

export function parseEvent(block) {
  if (!block || block.startsWith(':')) return null
  const lines = block.split(/\r?\n/)
  const event = lines.find(line => line.startsWith('event:'))
  const data = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart())
  return event && data.length ? { type: event.slice(6).trim(), data: JSON.parse(data.join('\n')) } : null
}

export async function streamTurn(body, onEvent, signal) {
  const response = await clinicRequest('/chat', { method: 'POST', body: JSON.stringify(body), signal })
  if (!response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new Error('登录状态可能已失效，请重新登录。')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let ended = false
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop()
      for (const block of blocks) {
        const record = parseEvent(block)
        if (record) {
          if (record.type === 'done') ended = true
          onEvent(record)
        }
      }
      if (done) break
    }
  } finally {
    reader.releaseLock()
  }
  if (!ended) throw new Error('连接已中断，可以使用原请求重试。')
}
