// Typed client for the EthicLens health API. Requests go through the Vite dev proxy (/api).

export type ComponentStatus = 'ok' | 'degraded' | 'unavailable' | 'disabled' | 'misconfigured' | 'error'

export interface DatabaseComponent {
  status: 'ok' | 'error'
  server_version: string | null
  pgvector_version: string | null
  vector_query_ok: boolean
  detail: string | null
}

export interface AIComponent {
  provider: string
  status: ComponentStatus
  model: string | null
  model_available: boolean
  server_version: string | null
  detail: string | null
}

export interface Readiness {
  status: 'ready' | 'degraded' | 'not_ready'
  time: string
  version: string
  environment: string
  components: {
    application: { status: 'ok' }
    database: DatabaseComponent
    ai: AIComponent
  }
  capabilities: { manual_workflow: boolean; ai_assistance: boolean }
}

export interface Liveness {
  status: 'alive'
  app: string
  version: string
  time: string
}

export class ApiError extends Error {}

async function getJson<T>(path: string, timeoutMs: number, acceptStatuses: number[] = [200]): Promise<T> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(path, { signal: ctrl.signal, headers: { Accept: 'application/json' } })
    if (!acceptStatuses.includes(res.status)) {
      throw new ApiError(`Backend returned HTTP ${res.status}`)
    }
    const type = res.headers.get('content-type') ?? ''
    if (!type.includes('application/json')) throw new ApiError('Backend returned a non-JSON response')
    return (await res.json()) as T
  } catch (err) {
    if (err instanceof ApiError) throw err
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(`Backend did not respond within ${timeoutMs / 1000}s`)
    }
    throw new ApiError('Backend unreachable')
  } finally {
    clearTimeout(timer)
  }
}

export const fetchLiveness = () => getJson<Liveness>('/api/v1/health/live', 5000)
// 503 still carries a structured readiness body (database not ready).
export const fetchReadiness = () => getJson<Readiness>('/api/v1/health/ready', 10000, [200, 503])
