import { apiFetch } from './auth'

export async function loadHistory(signal: AbortSignal) {
  const response = await apiFetch('/api/chat/history', { signal })
  if (!response.ok) throw new Error('读取历史失败')
  return (await response.json()).data as { role: 'user' | 'assistant'; content: string; scene?: string }[]
}

export async function streamAnswer(message: string, scene: string | undefined, signal: AbortSignal, append: (text: string) => void,
  hint: (text: string) => void) {
  const response = await apiFetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Practice-List': '1' },
    body: JSON.stringify({ message, scene }),
    signal,
  })
  if (!response.ok) throw new Error((await response.json()).error)
  if (!response.body) throw new Error('没有收到回答')

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) throw new Error('回答中断，请重试')
      const frames = (buffer + value).split(/\r?\n\r?\n/)
      buffer = frames.pop()!
      for (const frame of frames) {
        if (frame.startsWith(':')) continue
        const [event, data] = frame.split(/\r?\n/)
        const payload = JSON.parse(data.slice(5))
        if (!payload.success) throw new Error(payload.error)
        if (event === 'event: done') return payload.data.practice_ids as number[] | undefined
        if (event === 'event: tool') hint(payload.data.text)
        if (event === 'event: text') append(payload.data.text)
      }
    }
  } finally {
    await reader.cancel()
  }
}
