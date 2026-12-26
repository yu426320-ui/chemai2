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

export function useList<T>(path: string, paged = false) {
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const url = paged ? path + (path.includes('?') ? '&' : '?') + 'page=' + page : path
  const [items, setItems] = useState<T[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request<T[] | {items: T[]; total: number}>(url, undefined, 'GET', signal)
      .then(rows => {
        if (signal.aborted) return
        if (Array.isArray(rows)) setItems(rows)
        else {
          setItems(rows.items)
          setTotal(rows.total)
        }
      })
      .catch(e => { if (!signal.aborted) setError(e.message) })
      .finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [url, version])

  function reload() {
    setLoading(true)
    setError('')
    setVersion(v => v + 1)
  }

  function changePage(value: number) {
    setPage(value)
    reload()
  }

  const pagination = { current: page, total, pageSize: 20, hideOnSinglePage: true, showSizeChanger: false, onChange: changePage }
  return { items, loading, error, reload, pagination }
}
