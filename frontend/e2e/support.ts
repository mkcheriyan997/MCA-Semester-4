import { createHmac } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { expect, type Page } from '@playwright/test'
import { FIXTURES } from './global-setup'

export interface SeedUser {
  key: string
  id: string
  email: string
  password: string
  full_name: string
  totp_secret: string | null
}
export interface World {
  suffix: string
  users: Record<string, SeedUser>
  institutions: Record<string, string>
  committees: Record<string, string>
  studies: Record<string, string>
}

export const world = (): World => JSON.parse(readFileSync(FIXTURES, 'utf8'))

// RFC 4226/6238 TOTP (SHA-1, 6 digits, 30 s) - test-side only.
function base32(s: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  let bits = ''
  for (const c of s.replace(/=+$/, '').toUpperCase()) bits += alphabet.indexOf(c).toString(2).padStart(5, '0')
  const bytes = []
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2))
  return Buffer.from(bytes)
}

export function totp(secret: string, at = Date.now()): string {
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 1000 / 30)))
  const h = createHmac('sha1', base32(secret)).update(counter).digest()
  const o = h[h.length - 1] & 0xf
  const n = ((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).toString()
  return n.padStart(6, '0')
}

export async function signIn(page: Page, u: SeedUser) {
  await page.goto('/#/login')
  await page.getByLabel('Email address').fill(u.email)
  await page.getByLabel('Password').fill(u.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  if (u.totp_secret) {
    await expect(page).toHaveURL(/#\/mfa$/)
    await page.getByLabel('Authentication code').fill(totp(u.totp_secret))
    await page.getByRole('button', { name: 'Verify' }).click()
  }
  await expect(page.getByTestId('signed-in-as')).toHaveText(u.full_name)
}

const MAILPIT = process.env.ETHICLENS_MAILPIT_URL ?? 'http://127.0.0.1:8025'

/** Polls Mailpit (development mail sink) for the newest message to `to` containing `marker`. */
export async function mailLink(to: string, marker: string): Promise<string> {
  for (let i = 0; i < 40; i++) {
    const res = await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${to}"`)}`)
    const list = (await res.json()) as { messages: { ID: string }[] }
    for (const m of list.messages ?? []) {
      const msg = (await (await fetch(`${MAILPIT}/api/v1/message/${m.ID}`)).json()) as { Text: string }
      const match = msg.Text.match(new RegExp(`(http\\S*#/${marker}\\?token=[A-Za-z0-9_-]+)`))
      if (match) return match[1]
    }
    await new Promise((r) => setTimeout(r, 250))
  }
  throw new Error(`no ${marker} mail for ${to}`)
}
