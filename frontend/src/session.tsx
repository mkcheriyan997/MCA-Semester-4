import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, SESSION_EVENT, get, post } from './lib/http'
import type { SessionSummary } from './lib/types'

export type SessionStatus = 'loading' | 'anonymous' | 'authenticated' | 'unreachable'

interface SessionValue {
  status: SessionStatus
  summary: SessionSummary | null
  /** Why the user was signed out (session_expired / session_invalid), shown on the sign-in page. */
  endedReason: string | null
  refresh: () => Promise<SessionSummary | null>
  logout: () => Promise<void>
  can: (permission: string, institutionId?: string) => boolean
}

const Ctx = createContext<SessionValue | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<SessionStatus>('loading')
  const [summary, setSummary] = useState<SessionSummary | null>(null)
  const [endedReason, setEndedReason] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      const s = await get<SessionSummary>('/auth/session')
      setSummary(s)
      setStatus('authenticated')
      setEndedReason(null)
      return s
    } catch (err) {
      setSummary(null)
      if (err instanceof ApiError && err.status === 401) {
        setStatus('anonymous')
      } else {
        setStatus('unreachable')
      }
      return null
    }
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial session probe
    void refresh()
    const onEnded = (e: Event) => {
      setEndedReason((e as CustomEvent<string>).detail)
      setSummary(null)
      setStatus('anonymous')
    }
    window.addEventListener(SESSION_EVENT, onEnded)
    return () => window.removeEventListener(SESSION_EVENT, onEnded)
  }, [refresh])

  const logout = useCallback(async () => {
    try {
      await post('/auth/logout')
    } finally {
      setSummary(null)
      setStatus('anonymous')
      setEndedReason(null)
    }
  }, [])

  const can = useCallback(
    (permission: string, institutionId?: string) => {
      if (!summary) return false
      if (summary.platform.permissions.includes(permission)) return true
      return summary.institutions.some(
        (i) => (!institutionId || i.id === institutionId) && i.permissions.includes(permission),
      )
    },
    [summary],
  )

  return <Ctx.Provider value={{ status, summary, endedReason, refresh, logout, can }}>{children}</Ctx.Provider>
}

export function useSession(): SessionValue {
  const v = useContext(Ctx)
  if (!v) throw new Error('useSession outside SessionProvider')
  return v
}
