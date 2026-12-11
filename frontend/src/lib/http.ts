// JSON client for the EthicLens API. Session state lives ONLY in HttpOnly cookies set by
// the server; nothing credential-like is written to localStorage/sessionStorage. State-
// changing requests echo the CSRF cookie in X-CSRF-Token (double submit + server Origin check).

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export const SESSION_EVENT = 'ethiclens:session'

function csrfToken(): string | null {
  for (const part of document.cookie.split(';')) {
    const [k, ...v] = part.trim().split('=')
    if (k === '__Host-ethiclens_csrf' || k === 'ethiclens_csrf') return decodeURIComponent(v.join('='))
  }
  return null
}

const SESSION_CODES = new Set(['session_expired', 'session_invalid', 'not_authenticated'])

export async function api<T>(method: string, path: string, body?: unknown, timeoutMs = 15000): Promise<T> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') {
    const t = csrfToken()
    if (t) headers['X-CSRF-Token'] = t
  }
  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      signal: ctrl.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(0, 'timeout', 'The service did not respond in time. Try again.')
    }
    throw new ApiError(0, 'unreachable', 'The service is unreachable. Check that EthicLens is running.')
  } finally {
    clearTimeout(timer)
  }
  const type = res.headers.get('content-type') ?? ''
  const data = type.includes('application/json') ? await res.json() : null
  if (!res.ok) {
    const code: string = data?.error?.code ?? `http_${res.status}`
    const message: string = data?.error?.message ?? `The service returned HTTP ${res.status}.`
    if (res.status === 401 && SESSION_CODES.has(code) && path !== '/auth/session') {
      window.dispatchEvent(new CustomEvent(SESSION_EVENT, { detail: code }))
    }
    throw new ApiError(res.status, code, message)
  }
  return data as T
}

export const get = <T,>(path: string) => api<T>('GET', path)
export const post = <T,>(path: string, body: unknown = {}) => api<T>('POST', path, body)
export const patch = <T,>(path: string, body: unknown) => api<T>('PATCH', path, body)

/** Raw-body upload (PDF/DOCX bytes) with the same CSRF/session handling as JSON requests. */
export async function upload<T>(path: string, file: Blob, timeoutMs = 60000): Promise<T> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  const headers: Record<string, string> = { Accept: 'application/json', 'Content-Type': 'application/octet-stream' }
  const t = csrfToken()
  if (t) headers['X-CSRF-Token'] = t
  try {
    const res = await fetch(`/api/v1${path}`, { method: 'POST', headers, body: file, credentials: 'same-origin', signal: ctrl.signal })
    const data = (res.headers.get('content-type') ?? '').includes('application/json') ? await res.json() : null
    if (!res.ok) throw new ApiError(res.status, data?.error?.code ?? `http_${res.status}`, data?.error?.message ?? `HTTP ${res.status}`)
    return data as T
  } catch (err) {
    if (err instanceof ApiError) throw err
    throw new ApiError(0, 'unreachable', 'The upload did not complete. Check that EthicLens is running.')
  } finally {
    clearTimeout(timer)
  }
}
