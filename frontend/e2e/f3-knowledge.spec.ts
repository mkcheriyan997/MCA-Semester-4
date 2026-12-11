import { expect, test } from '@playwright/test'
import { signIn, world } from './support'

// F3 end-to-end against the LIVE local stack: real ingested official corpus, real PostgreSQL,
// real local embedding model. Synthetic accounts only.
test.describe.configure({ mode: 'serial' })

test('institution staff member searches the guidelines, sees exact locations and verifies a quotation', async ({ page }) => {
  const w = world()
  await signIn(page, w.users.auditor_a) // users not used by the F2 specs: TOTP replay protection
  await page.getByTestId('nav-kb-search').click()
  await expect(page.getByTestId('coverage-limits')).toContainText('scanned')
  await page.getByLabel('Search the knowledge base').fill('What is the quorum for an ethics committee meeting?')
  await page.getByTestId('kb-search-submit').click()
  const box = page.getByTestId('kb-result').filter({ hasText: 'Box 4.2 Quorum requirements' }).first()
  await expect(box).toBeVisible({ timeout: 15_000 })
  await expect(box.getByTestId('passage-location')).toHaveText('PDF p. 45 (printed 30)')
  await expect(box.getByTestId('source-text')).toContainText('Official source text (verbatim)')
  await box.getByText('Check a quotation against this passage').click()
  await box.getByLabel('Quoted text').fill('A minimum of five members present in the meeting room.')
  await box.getByRole('button', { name: 'Verify quotation' }).click()
  await expect(box.getByTestId('evidence-check')).toHaveText('Evidence verified')
  await expect(box.getByTestId('evidence-result')).toContainText('not verified (F5)')
  await box.getByLabel('Quoted text').fill('A minimum of three members present in the meeting room.')
  await box.getByRole('button', { name: 'Verify quotation' }).click()
  await expect(box.getByTestId('evidence-check')).toContainText('Failed (quote not found')
})

test('source detail shows provenance, coverage warnings and a verified original download', async ({ page }) => {
  const w = world()
  await signIn(page, w.users.hoi_a)
  await page.goto('/#/app/kb/sources')
  await page.getByLabel('Filter by title, register ID or authority').fill('SRC-031')
  await page.getByLabel('Filter by title, register ID or authority').press('Enter')
  await page.getByTestId('source-row').filter({ hasText: 'SRC-031' }).getByRole('link').click()
  await expect(page.getByTestId('coverage-warning').first()).toContainText('OCR is not authorised')
  const href = await page.getByTestId('download-original').first().getAttribute('href')
  const res = await page.request.get(href!)
  expect(res.status()).toBe(200)
  expect(res.headers()['content-disposition']).toMatch(/^attachment;/)
  expect(res.headers()['x-content-type-options']).toBe('nosniff')
  expect((await res.body()).subarray(0, 5).toString()).toBe('%PDF-')
})

test('requirement baseline is available to EC office holders but not to researchers', async ({ page, browser }) => {
  const w = world()
  await signIn(page, w.users.ms_a)
  await page.getByTestId('nav-kb-requirements').click()
  await expect(page.getByTestId('requirements-notice')).toContainText('not an active rule')
  await page.getByLabel('Source location').selectOption('clause_located')
  await page.getByTestId('requirement-row').first().getByRole('link').click()
  await expect(page.getByTestId('baseline-paraphrase')).toContainText('not source text')
  await expect(page.getByTestId('source-text')).toContainText('Official source text (verbatim)')
  const other = await browser.newContext()
  const p2 = await other.newPage()
  await signIn(p2, w.users.researcher_a)
  await expect(p2.getByTestId('nav-kb-search')).toBeVisible()
  await expect(p2.getByTestId('nav-kb-requirements')).toHaveCount(0)
  await p2.goto('/#/app/kb/requirements')
  await expect(p2.getByTestId('forbidden')).toBeVisible()
  await other.close()
})
