import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { api } from './lib/http'
import type { SessionSummary } from './lib/types'

type Handler = { status: number; body: unknown }
type Routes = Record<string, Handler | ((init: RequestInit) => Handler)>

const calls: { method: string; url: string; headers: Record<string, string>; credentials?: string }[] = []

function mockApi(routes: Routes) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? 'GET'
      calls.push({ method, url, headers: (init.headers ?? {}) as Record<string, string>, credentials: init.credentials })
      const path = url.replace('/api/v1', '').split('?')[0]
      const h = routes[`${method} ${path}`]
      if (!h) return new Response(JSON.stringify({ error: { code: 'not_found', message: 'Not found.' } }), { status: 404, headers: { 'content-type': 'application/json' } })
      const r = typeof h === 'function' ? h(init) : h
      return new Response(JSON.stringify(r.body), { status: r.status, headers: { 'content-type': 'application/json' } })
    }),
  )
}

const UNAUTH: Handler = { status: 401, body: { error: { code: 'not_authenticated', message: 'Sign in to continue.' } } }

function summary(over: Partial<SessionSummary> = {}): SessionSummary {
  return {
    user: { id: 'u1', email: 'admin.a@example.test', full_name: 'Synthetic Admin A', is_synthetic: true },
    mfa: { state: 'verified', enrolled: true },
    session: { idle_expires_at: '2026-12-09T12:00:00Z', absolute_expires_at: '2026-12-09T20:00:00Z' },
    platform: { roles: [], permissions: [] },
    institutions: [
      {
        id: 'i1',
        code: 'SYN-A',
        name: 'Synthetic Institute A',
        is_synthetic: true,
        roles: ['institution_admin'],
        role_names: ['Institution administrator'],
        permissions: ['institution.user.read', 'institution.user.invite', 'institution.role.assign', 'institution.audit.read', 'institution.committee.read'],
        committees: [],
      },
    ],
    ...over,
  }
}

beforeEach(() => {
  calls.length = 0
  document.cookie = 'ethiclens_csrf=csrf-value-123; path=/'
})
afterEach(() => {
  vi.unstubAllGlobals()
  window.location.hash = ''
  document.cookie = 'ethiclens_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/'
})

describe('authentication flows', () => {
  it('redirects the protected area to sign-in when there is no session', async () => {
    mockApi({ 'GET /auth/session': UNAUTH })
    window.location.hash = '#/app'
    render(<App pollMs={0} />)
    await waitFor(() => expect(window.location.hash).toBe('#/login'))
    expect(await screen.findByTestId('login-form')).toBeInTheDocument()
  })

  it('routes staff to MFA verification after a correct password', async () => {
    let signedIn = false
    mockApi({
      'GET /auth/session': () => (signedIn ? { status: 200, body: summary({ mfa: { state: 'required', enrolled: true } }) } : UNAUTH),
      'POST /auth/login': () => {
        signedIn = true
        return { status: 200, body: { mfa: 'required', user: {} } }
      },
    })
    window.location.hash = '#/login'
    render(<App pollMs={0} />)
    fireEvent.change(await screen.findByLabelText('Email address'), { target: { value: 'admin.a@example.test' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'Synthetic-Password-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(window.location.hash).toBe('#/mfa'))
    expect(await screen.findByText('Two-step verification')).toBeInTheDocument()
    // No credential material is kept in web storage.
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('shows the generic server message on failed sign-in', async () => {
    mockApi({
      'GET /auth/session': UNAUTH,
      'POST /auth/login': { status: 401, body: { error: { code: 'invalid_credentials', message: 'Sign-in failed. Check your email address and password, or try again later.' } } },
    })
    window.location.hash = '#/login'
    render(<App pollMs={0} />)
    fireEvent.change(await screen.findByLabelText('Email address'), { target: { value: 'x@example.test' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'nope-nope-nope' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Sign-in failed')
  })

  it('shows the disabled-account state returned by the server', async () => {
    mockApi({
      'GET /auth/session': UNAUTH,
      'POST /auth/login': { status: 403, body: { error: { code: 'account_disabled', message: 'This account has been disabled.' } } },
    })
    window.location.hash = '#/login'
    render(<App pollMs={0} />)
    fireEvent.change(await screen.findByLabelText('Email address'), { target: { value: 'x@example.test' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'whatever-long-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByTestId('forbidden')).toHaveTextContent('This account has been disabled.')
  })

  it('returns to sign-in with an explanation when the session expires', async () => {
    mockApi({
      'GET /auth/session': { status: 200, body: summary() },
      'GET /me/studies': { status: 401, body: { error: { code: 'session_expired', message: 'Your session has expired.' } } },
    })
    window.location.hash = '#/app/studies'
    render(<App pollMs={0} />)
    await waitFor(() => expect(window.location.hash).toBe('#/login'))
    expect(await screen.findByTestId('session-ended')).toHaveTextContent('session expired')
  })

  it('reads one-time tokens from the URL fragment and removes them from the address bar', async () => {
    mockApi({ 'GET /auth/session': UNAUTH })
    window.location.hash = '#/activate?token=synthetic-activation-token-1234'
    render(<App pollMs={0} />)
    expect(await screen.findByTestId('activate-form')).toBeInTheDocument()
    expect(window.location.hash).toBe('#/activate')
  })
})

describe('authenticated shell', () => {
  it('builds navigation from the server-granted permissions', async () => {
    mockApi({ 'GET /auth/session': { status: 200, body: summary() } })
    window.location.hash = '#/app'
    render(<App pollMs={0} />)
    expect(await screen.findByTestId('nav-members')).toHaveAttribute('href', '#/app/i/i1/members')
    expect(screen.getByTestId('nav-audit')).toBeInTheDocument()
    expect(screen.queryByTestId('nav-platform-institutions')).toBeNull()
  })

  it('shows platform navigation only to platform administrators', async () => {
    mockApi({
      'GET /auth/session': {
        status: 200,
        body: summary({
          platform: { roles: ['platform_admin'], permissions: ['platform.institution.manage', 'platform.security_log.read'] },
          institutions: [],
        }),
      },
    })
    window.location.hash = '#/app'
    render(<App pollMs={0} />)
    expect(await screen.findByTestId('nav-platform-institutions')).toBeInTheDocument()
    expect(screen.queryByTestId('nav-members')).toBeNull()
  })

  it('renders an explicit not-permitted state for 403 responses', async () => {
    mockApi({
      'GET /auth/session': { status: 200, body: summary() },
      'GET /studies/s1': { status: 403, body: { error: { code: 'forbidden', message: 'You do not have permission to perform this action.' } } },
      'GET /studies/s1/access': { status: 403, body: { error: { code: 'forbidden', message: 'No.' } } },
    })
    window.location.hash = '#/app/studies/s1'
    render(<App pollMs={0} />)
    expect(await screen.findByTestId('forbidden')).toHaveTextContent('Not permitted')
  })

  it('renders hostile text as literal text (no HTML injection)', async () => {
    const payload = '<img src=x onerror="window.__xss=1">'
    mockApi({
      'GET /auth/session': { status: 200, body: summary({ user: { id: 'u1', email: 'a@example.test', full_name: payload, is_synthetic: true } }) },
      'GET /me/studies': {
        status: 200,
        body: [{ id: 's1', reference_code: 'SYN-1', title: payload, committee_id: 'c', recused: false, assigned: true, access: {} }],
      },
    })
    window.location.hash = '#/app/studies'
    const { container } = render(<App pollMs={0} />)
    await screen.findByTestId('study-SYN-1')
    expect(container.querySelector('img[src="x"]')).toBeNull()
    expect(screen.getAllByText(payload).length).toBeGreaterThan(0)
    expect((window as unknown as { __xss?: number }).__xss).toBeUndefined()
  })

  it('shows a service-error state when the API is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
    window.location.hash = '#/app'
    render(<App pollMs={0} />)
    expect(await screen.findByTestId('service-error')).toHaveTextContent('unreachable')
  })
})

describe('http client', () => {
  it('sends the CSRF header on state-changing requests only, with same-origin credentials', async () => {
    mockApi({ 'GET /me': { status: 200, body: {} }, 'POST /auth/logout': { status: 200, body: {} } })
    await act(async () => {
      await api('GET', '/me')
      await api('POST', '/auth/logout', {})
    })
    const [g, p] = calls
    expect(g.headers['X-CSRF-Token']).toBeUndefined()
    expect(p.headers['X-CSRF-Token']).toBe('csrf-value-123')
    expect(p.credentials).toBe('same-origin')
  })
})
