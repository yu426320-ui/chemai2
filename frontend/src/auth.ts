interface Session {
  access_token: string
  refresh_token: string
  user: { id: number; name: string; role: 'teacher' | 'student' | 'admin' }
}

const key = 'chemai.session'
let session: Session | null = JSON.parse(sessionStorage.getItem(key) ?? 'null')
const listeners = new Set<() => void>()

export function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function getSession() {
  return session
}

function setSession(next: Session | null) {
  session = next
  if (next) sessionStorage.setItem(key, JSON.stringify(next))
  else sessionStorage.removeItem(key)
  listeners.forEach(listener => listener())
}

export async function login(credentials: { username: string; password: string }) {
  const response = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(credentials),
  })
  if (response.status === 401) return '未授权'
  if (!response.ok) return '登录服务暂时不可用，请稍后重试'
  setSession((await response.json()).data)
  return ''
}

let refreshing: Promise<void> | null = null

async function refresh(previous: Session) {
  try {
    const response = await fetch('/api/auth/refresh', {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + previous.refresh_token },
    })
    if (!response.ok) throw new Error('未授权')
    const { data } = await response.json()
    if (session?.access_token === previous.access_token) setSession({ ...previous, ...data })
  } catch {
    if (session?.access_token === previous.access_token) setSession(null)
  } finally {
    refreshing = null
  }
}

export async function apiFetch(path: string, init: RequestInit = {}) {
  const send = async (token: string) => {
    const headers = new Headers(init.headers)
    headers.set('Authorization', 'Bearer ' + token)
    const response = await fetch(path, { ...init, headers })
    const profile = response.headers.get('X-ChemAI-User')
    if (profile && response.ok && !init.signal?.aborted && session?.access_token === token) {
      const user: Session['user'] = JSON.parse(profile)
      if (user.id === session.user.id && (user.role !== session.user.role || user.name !== session.user.name)) {
        setSession({ ...session, user })
      }
    }
    return response
  }

  const previous = session
  if (!previous) throw new Error('未授权')
  const response = await send(previous.access_token)
  if (response.status !== 401 || init.signal?.aborted) return response

  // 迟到的 401 直接使用已刷新的凭证，不能重放到新登录的账号。
  if (session?.access_token === previous.access_token) await (refreshing ??= refresh(previous))
  const renewed = session
  if (!renewed || renewed.refresh_token !== previous.refresh_token) return response
  const retry = await send(renewed.access_token)
  if (retry.status === 401 && session?.access_token === renewed.access_token) setSession(null)
  return retry
}
