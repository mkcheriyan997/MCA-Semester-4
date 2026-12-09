import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchLiveness, fetchReadiness, type Liveness, type Readiness } from '../lib/api'

export interface SystemStatus {
  loading: boolean
  liveness: Liveness | null
  readiness: Readiness | null
  error: string | null
  checkedAt: Date | null
  refresh: () => void
}

export function useSystemStatus(intervalMs = 30000): SystemStatus {
  const [state, setState] = useState<Omit<SystemStatus, 'refresh'>>({
    loading: true,
    liveness: null,
    readiness: null,
    error: null,
    checkedAt: null,
  })
  const seq = useRef(0)

  // Fetches and stores results; setState only runs in async callbacks.
  const load = useCallback(() => {
    const id = ++seq.current
    Promise.all([fetchLiveness(), fetchReadiness()])
      .then(([liveness, readiness]) => {
        if (id === seq.current)
          setState({ loading: false, liveness, readiness, error: null, checkedAt: new Date() })
      })
      .catch((err: Error) => {
        if (id === seq.current)
          setState({ loading: false, liveness: null, readiness: null, error: err.message, checkedAt: new Date() })
      })
  }, [])

  const refresh = useCallback(() => {
    setState((s) => ({ ...s, loading: true }))
    load()
  }, [load])

  useEffect(() => {
    load()
    if (intervalMs <= 0) return
    const t = setInterval(load, intervalMs)
    return () => clearInterval(t)
  }, [load, intervalMs])

  return { ...state, refresh }
}
