import { useHashRoute } from './hooks/useHashRoute'
import { useSystemStatus } from './hooks/useSystemStatus'
import { Dashboard } from './pages/Dashboard'
import { Landing } from './pages/Landing'

export default function App({ pollMs = 30000 }: { pollMs?: number }) {
  const route = useHashRoute()
  const status = useSystemStatus(pollMs)
  return route === 'dashboard' ? <Dashboard status={status} /> : <Landing status={status} />
}
