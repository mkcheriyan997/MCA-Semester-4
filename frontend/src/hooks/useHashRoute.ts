import { useEffect, useState } from 'react'

export type Route = 'home' | 'dashboard'

const parse = (hash: string): Route => (hash.replace(/^#\/?/, '').startsWith('dashboard') ? 'dashboard' : 'home')

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
