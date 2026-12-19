import { useEffect, useState } from 'react'
import { apiFetch } from './auth'

export interface Question {
  id: number
  content: string
  type: 'single' | 'multiple' | 'blank'
  options: string[]
}

export const labels = { single: '单选', multiple: '多选', blank: '填空' }
export const letter = (index: number) => String.fromCharCode(65 + index)

export async function request<T>(path: string, body?: object, method = body ? 'POST' : 'GET', signal?: AbortSignal): Promise<T> {
  const response = await apiFetch('/api' + path, {
    method, signal,
    headers: body && { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error)
  return result.data
}

export function useList<T>(path: string) {
  const [items, setItems] = useState<T[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request<T[]>(path, undefined, 'GET', signal)
      .then(rows => { if (!signal.aborted) setItems(rows) })
      .catch(e => { if (!signal.aborted) setError(e.message) })
      .finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [path, version])

  function reload() {
    setLoading(true)
    setError('')
    setVersion(v => v + 1)
  }

  return { items, loading, error, reload }
}
