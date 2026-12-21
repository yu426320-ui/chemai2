import { useEffect, useState } from 'react'
import { apiFetch } from './auth'

export interface Point {
  id: number
  name: string
  aliases: string[]
  question_count: number
  parent_id: number | null
  children: Point[]
}

export const pointsPath = '/api/knowledge-points'

export function pointLabel(point: Point) {
  return point.name + ' #' + point.id
}

export function usePoints() {
  const [roots, setRoots] = useState<Point[]>([])
  const [version, setVersion] = useState(0)
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await apiFetch(pointsPath, { signal: controller.signal })
        const result = await response.json()
        if (!response.ok || !result.success) throw new Error()
        if (controller.signal.aborted) return
        setRoots(result.data)
        setStatus('ready')
      } catch {
        if (!controller.signal.aborted) setStatus('error')
      }
    }
    void load()
    return () => controller.abort()
  }, [version])

  function reload() {
    setStatus('loading')
    setVersion(v => v + 1)
  }

  return { roots, status, reload }
}
