import { useEffect, useRef, useState } from 'react'

export interface Resource<T> {
  data: T | null
  error: unknown
  loading: boolean
  reload: () => void
}

/** Fetches when the serialisable `deps` change (or on reload). Keeps the previous data
 * while reloading; `loading` is derived, so no state is set synchronously in effects. */
export function useResource<T>(fetcher: () => Promise<T>, deps: unknown[]): Resource<T> {
  const [tick, setTick] = useState(0)
  const key = JSON.stringify([...deps, tick])
  const [state, setState] = useState<{ key: string | null; data: T | null; error: unknown }>({
    key: null,
    data: null,
    error: null,
  })
  const fetcherRef = useRef(fetcher)
  useEffect(() => {
    fetcherRef.current = fetcher
  })
  useEffect(() => {
    let alive = true
    fetcherRef.current().then(
      (data) => alive && setState({ key, data, error: null }),
      (error) => alive && setState((s) => ({ key, data: s.data, error })),
    )
    return () => {
      alive = false
    }
  }, [key])
  const loading = state.key !== key
  return { data: state.data, error: loading ? null : state.error, loading, reload: () => setTick((t) => t + 1) }
}
