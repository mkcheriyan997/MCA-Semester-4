import { expect, test } from '@playwright/test'
import { mailLink, signIn, totp, world } from './support'

// F2 end-to-end checks against the LIVE local stack with synthetic fixtures only.
test.describe.configure({ mode: 'serial' })

test('researcher signs in without MFA, sees only own study summary, signs out', async ({ page }) => {
  const w = world()
  await signIn(page, w.users.researcher_a)
  await expect(page.getByTestId('role-list')).toContainText('Researcher')
  await expect(page.getByTestId('nav-members')).toHaveCount(0) // no admin navigation
  await page.getByTestId('nav-studies').click()
  const ref = `SYN-A1-${w.suffix}`.toUpperCase()
  await page.getByTestId(`study-${ref}`).click()
  await expect(page.getByText('owner_summary')).toBeVisible()
  await expect(page.getByTestId('confidential-section')).toHaveCount(0)
  // Unauthorized area: server answers 403, UI shows an explicit state.
  await page.goto(`/#/app/i/${w.institutions.A}/members`)
  await expect(page.getByTestId('forbidden')).toBeVisible()
  await page.getByTestId('sign-out').click()
  await expect(page).toHaveURL(/#\/login$/)
  await page.goto('/#/app')
  await expect(page).toHaveURL(/#\/login$/)
})

test('assigned reviewer reads confidential material; recused member cannot', async ({ page, browser }) => {
  const w = world()
  const ref = `SYN-A1-${w.suffix}`.toUpperCase()
  await signIn(page, w.users.member_a)
  await page.goto(`/#/app/studies/${w.studies.A1}`)
  await expect(page.getByTestId('confidential-section')).toBeVisible()
  const other = await browser.newContext()
  const p2 = await other.newPage()
  await signIn(p2, w.users.conflicted_a)
  await p2.getByTestId('nav-studies').click()
  await expect(p2.getByTestId(`study-${ref}`)).toBeVisible()
  await p2.getByTestId(`study-${ref}`).click()
  await expect(p2.getByTestId('forbidden')).toBeVisible()
  await expect(p2.getByTestId('confidential-section')).toHaveCount(0)
  await other.close()
})

test('institution admin invites a staff member: Mailpit activation, MFA enrolment, recovery codes', async ({ page, browser }) => {
  const w = world()
  const email = `auditor.${w.suffix}@example.test`
  const hostileName = `<img src=x onerror="window.__xss=1"> Auditor ${w.suffix}`
  await signIn(page, w.users.admin_a)
  await page.getByTestId('nav-members').click()
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Full name').fill(hostileName)
  await page.getByLabel('Initial role (optional)').selectOption('institution_auditor')
  await page.getByRole('button', { name: 'Send invitation' }).click()
  await expect(page.getByTestId('invite-done')).toBeVisible()
  // Hostile text is rendered literally, never as HTML.
  await expect(page.getByTestId(`member-${email}`)).toContainText('<img src=x')
  expect(await page.evaluate(() => (globalThis as unknown as { __xss?: number }).__xss)).toBeUndefined()

  const link = await mailLink(email, 'activate')
  const ctx = await browser.newContext()
  const p = await ctx.newPage()
  await p.goto(link)
  await expect(p).toHaveURL(/#\/activate$/) // token scrubbed from the address bar
  const password = `Activated-${w.suffix}-Passphrase`
  await p.getByLabel('New password', { exact: true }).fill(password)
  await p.getByLabel('Repeat new password').fill(password)
  await p.getByRole('button', { name: 'Activate account' }).click()
  await expect(p.getByTestId('activation-done')).toBeVisible()
  // Link is single-use.
  const p3 = await ctx.newPage()
  await p3.goto(link)
  await p3.getByLabel('New password', { exact: true }).fill(password)
  await p3.getByLabel('Repeat new password').fill(password)
  await p3.getByRole('button', { name: 'Activate account' }).click()
  await expect(p3.getByRole('alert')).toContainText('invalid or has expired')
  await p3.close()

  await p.goto('/#/login')
  await p.getByLabel('Email address').fill(email)
  await p.getByLabel('Password').fill(password)
  await p.getByRole('button', { name: 'Sign in' }).click()
  await expect(p).toHaveURL(/#\/mfa\/enroll$/)
  await p.getByText('Can’t scan? Enter the key manually').click()
  const secret = (await p.getByTestId('totp-secret').textContent())!.trim()
  await p.getByLabel('Authentication code').fill(totp(secret))
  await p.getByRole('button', { name: 'Confirm' }).click()
  await expect(p.getByTestId('recovery-codes').locator('li')).toHaveCount(10)
  await p.getByTestId('codes-saved').click()
  await expect(p.getByTestId('nav-audit')).toBeVisible()
  await p.getByTestId('nav-audit').click()
  await expect(p.getByText('membership.created').first()).toBeVisible()
  await ctx.close()
})

test('password recovery via Mailpit revokes the old password', async ({ page }) => {
  const w = world()
  const u = w.users.member2_a
  await page.goto('/#/forgot-password')
  await page.getByLabel('Email address').fill(u.email)
  await page.getByRole('button', { name: 'Send reset link' }).click()
  await expect(page.getByTestId('forgot-done')).toBeVisible()
  const link = await mailLink(u.email, 'reset-password')
  await page.goto(link)
  const fresh = `Recovered-${w.suffix}-Passphrase`
  await page.getByLabel('New password', { exact: true }).fill(fresh)
  await page.getByLabel('Repeat new password').fill(fresh)
  await page.getByRole('button', { name: 'Update password' }).click()
  await expect(page.getByTestId('reset-done')).toBeVisible()
  await page.goto('/#/login')
  await page.getByLabel('Email address').fill(u.email)
  await page.getByLabel('Password').fill(u.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Sign-in failed')
  await signIn(page, { ...u, password: fresh })
})

test('expired or removed session returns to sign-in with an explanation', async ({ page, context }) => {
  const w = world()
  await signIn(page, w.users.chair_a)
  await context.clearCookies()
  await page.getByTestId('nav-studies').click()
  await expect(page).toHaveURL(/#\/login$/)
  await expect(page.getByTestId('session-ended')).toBeVisible()
})

test('platform administrator sees platform tools but no committee records', async ({ page }) => {
  const w = world()
  await signIn(page, w.users.platform_admin)
  await page.getByTestId('nav-platform-security').click()
  await expect(page.getByTestId('chain-status')).toContainText('intact')
  await page.goto(`/#/app/c/${w.committees.A}`)
  await expect(page.getByTestId('forbidden')).toBeVisible()
})
