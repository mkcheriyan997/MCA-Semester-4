import { render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

const live = { status: 'alive', app: 'EthicLens', version: '0.1.0', time: 't' }
const ready = (status: string, aiStatus: string, dbStatus = 'ok') => ({
  status,
  time: 't',
  version: '0.1.0',
  environment: 'test',
  components: {
    application: { status: 'ok' },
    database: {
      status: dbStatus,
      server_version: '17.7',
      pgvector_version: dbStatus === 'ok' ? '0.8.7' : null,
      vector_query_ok: dbStatus === 'ok',
      detail: null,
    },
    ai: { provider: 'ollama', status: aiStatus, model: 'qwen3:8b', model_available: aiStatus === 'ok', server_version: null, detail: null },
  },
  capabilities: { manual_workflow: dbStatus === 'ok', ai_assistance: aiStatus === 'ok' && dbStatus === 'ok' },
})

function mockFetch(readyBody: object | null, readyStatus = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      if (readyBody === null) throw new TypeError('Failed to fetch')
      const body = url.endsWith('/live') ? live : readyBody
      const status = url.endsWith('/live') ? 200 : readyStatus
      return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    }),
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.location.hash = ''
})

describe('EthicLens shell', () => {
  it('renders the landing page with live status', async () => {
    mockFetch(ready('ready', 'ok'))
    render(<App pollMs={0} />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/research ethics review/i)
    await waitFor(() => expect(screen.getByTestId('landing-status')).toHaveTextContent('ready'))
  })

  it('shows ready components on the dashboard', async () => {
    window.location.hash = '#/dashboard'
    mockFetch(ready('ready', 'ok'))
    render(<App pollMs={0} />)
    await waitFor(() => expect(screen.getByTestId('overall-status')).toHaveTextContent('All systems ready'))
    expect(screen.getByTestId('component-database')).toHaveTextContent('0.8.7')
    expect(screen.getByTestId('nav-assessment')).toBeDisabled()
    expect(screen.getByTestId('nav-assessment')).toHaveTextContent('Planned')
  })

  it('shows degraded state when AI is unavailable, manual workflow still available', async () => {
    window.location.hash = '#/dashboard'
    mockFetch(ready('degraded', 'unavailable'))
    render(<App pollMs={0} />)
    await waitFor(() => expect(screen.getByTestId('overall-status')).toHaveAttribute('data-status', 'degraded'))
    expect(screen.getByText('Manual workflow available')).toBeInTheDocument()
    expect(screen.getByText('AI assistance unavailable')).toBeInTheDocument()
  })

  it('shows not-ready state from a 503 readiness body', async () => {
    window.location.hash = '#/dashboard'
    mockFetch(ready('not_ready', 'ok', 'error'), 503)
    render(<App pollMs={0} />)
    await waitFor(() => expect(screen.getByTestId('overall-status')).toHaveAttribute('data-status', 'not_ready'))
  })

  it('shows an explicit error when the backend is unreachable', async () => {
    window.location.hash = '#/dashboard'
    mockFetch(null)
    render(<App pollMs={0} />)
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Backend unreachable'))
  })
})
