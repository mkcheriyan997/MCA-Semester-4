import { useEffect, useState } from 'react'

// Hash routing (#/path?query): the SPA is served statically and the backend never sees
// route paths. One-time account tokens arrive as #/activate?token=... so they are not
// sent to any server in the request line or Referer, and are not written to access logs.

export interface HashRoute {
  path: string // e.g. "/app/studies/123"
  segments: string[]
  query: URLSearchParams
}

export function parseHash(hash: string): HashRoute {
  const raw = hash.replace(/^#/, '') || '/'
  const [p, q = ''] = raw.split('?', 2)
  const path = p.startsWith('/') ? p : `/${p}`
  return { path, segments: path.split('/').filter(Boolean), query: new URLSearchParams(q) }
}

export function navigate(path: string): void {
  window.location.hash = `#${path}`
}

/** Removes ?token=... from the address bar once it has been read. */
export function scrubQuery(): void {
  const { path } = parseHash(window.location.hash)
  window.history.replaceState(null, '', `${window.location.pathname}#${path}`)
}

export function useHashRoute(): HashRoute {
  const [route, setRoute] = useState<HashRoute>(() => parseHash(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
