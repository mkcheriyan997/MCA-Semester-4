import { expect, test } from '@playwright/test'

// Browser smoke tests against the LIVE local stack (frontend -> Vite proxy -> FastAPI).
// The live test proves real connectivity; the routed tests simulate failures in the
// browser only (no service is stopped).

test('landing page loads', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveTitle('EthicLens')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Research ethics review')
  await expect(page.getByText('Development build · F2 access foundation')).toBeVisible()
  await expect(page.getByTestId('header-sign-in')).toHaveAttribute('href', '#/login')
})

test('dashboard shows live component status from the backend', async ({ page }) => {
  await page.goto('/#/dashboard')
  const overall = page.getByTestId('overall-status')
  await expect(overall).toHaveAttribute('data-status', /ready|degraded/, { timeout: 15_000 })
  await expect(page.getByTestId('component-database')).toContainText('pgvector')
  await expect(page.getByTestId('component-database')).toContainText('passed')
  await expect(page.getByTestId('component-local-ai')).toContainText('Configured model available')
  // F2: public status is minimal - no model names or versions are disclosed.
  await expect(page.getByTestId('component-local-ai')).not.toContainText('qwen3')
  // Live stack is expected fully ready in verification runs.
  await expect(overall).toHaveAttribute('data-status', 'ready')
})

test('planned modules are shown as unavailable, not implemented', async ({ page }) => {
  await page.goto('/#/dashboard')
  for (const key of ['extraction', 'assessment', 'submissions', 'workflows']) {
    const item = page.getByTestId(`nav-${key}`)
    await expect(item).toBeDisabled()
    await expect(item).toContainText('Planned')
  }
  // F3: the knowledge base is implemented (authenticated workspace), no longer a planned placeholder
  await expect(page.getByTestId('nav-knowledge')).toHaveCount(0)
})

test('AI-degraded readiness is displayed without breaking the UI', async ({ page }) => {
  await page.route('**/api/v1/health/ready', async (route) => {
    const res = await route.fetch()
    const body = await res.json()
    body.status = 'degraded'
    body.components.ai = { status: 'unavailable', model_available: false }
    body.capabilities.ai_assistance = false
    await route.fulfill({ response: res, json: body })
  })
  await page.goto('/#/dashboard')
  await expect(page.getByTestId('overall-status')).toHaveAttribute('data-status', 'degraded')
  await expect(page.getByText('Manual workflow available')).toBeVisible()
  await expect(page.getByText('AI assistance unavailable')).toBeVisible()
})

test('backend unreachable shows an explicit error state', async ({ page }) => {
  await page.route('**/api/v1/health/**', (route) => route.abort('connectionrefused'))
  await page.goto('/#/dashboard')
  await expect(page.getByRole('alert')).toContainText('Backend unreachable')
})

test('dashboard is usable on a mobile viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#/dashboard')
  await page.getByRole('button', { name: 'Toggle navigation' }).click()
  const mobileNav = page.getByTestId('mobile-nav')
  await expect(mobileNav.getByTestId('nav-assessment')).toBeVisible()
  await expect(mobileNav.getByTestId('nav-assessment')).toBeDisabled()
})
