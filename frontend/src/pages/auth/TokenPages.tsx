import { useState } from 'react'
import { Alert, Field, Form } from '../../components/ui'
import { scrubQuery } from '../../hooks/useHashRoute'
import { post } from '../../lib/http'
import { AuthLayout } from './AuthLayout'

const SIGN_IN = (
  <a className="text-brand-700 hover:underline" href="#/login">
    Go to sign in
  </a>
)

/** Reads ?token= once, then removes it from the address bar and history entry. */
function useOneTimeToken(query: URLSearchParams): string {
  const [token] = useState(() => {
    const t = query.get('token') ?? ''
    if (t) scrubQuery()
    return t
  })
  return token
}

function PasswordPair({ pw, setPw, pw2, setPw2 }: { pw: string; setPw: (v: string) => void; pw2: string; setPw2: (v: string) => void }) {
  return (
    <>
      <Field
        label="New password"
        name="new-password"
        type="password"
        autoComplete="new-password"
        value={pw}
        onChange={setPw}
        hint="At least 12 characters. Long passphrases are encouraged; avoid your name or email address."
      />
      <Field label="Repeat new password" name="new-password-2" type="password" autoComplete="new-password" value={pw2} onChange={setPw2} />
    </>
  )
}

function mismatch(a: string, b: string) {
  if (a !== b) throw new Error('mismatch')
}

function friendly(fn: () => Promise<void>, onMismatch: () => void) {
  return async () => {
    try {
      await fn()
    } catch (e) {
      if (e instanceof Error && e.message === 'mismatch') {
        onMismatch()
        return
      }
      throw e
    }
  }
}

export function Activate({ query }: { query: URLSearchParams }) {
  const token = useOneTimeToken(query)
  const [name, setName] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [done, setDone] = useState(false)
  const [warn, setWarn] = useState<string | null>(null)
  const submit = friendly(async () => {
    mismatch(pw, pw2)
    await post('/auth/activate', { token, password: pw, ...(name ? { full_name: name } : {}) })
    setDone(true)
  }, () => setWarn('The passwords do not match.'))
  return (
    <AuthLayout title="Activate your account">
      {!token && <Alert>This activation link is incomplete. Use the link from your invitation email.</Alert>}
      {done ? (
        <Alert tone="success" testId="activation-done">
          Your account is active. {SIGN_IN}
        </Alert>
      ) : (
        token && (
          <Form onSubmit={submit} submitLabel="Activate account" testId="activate-form">
            {warn && <Alert>{warn}</Alert>}
            <Field label="Full name (optional)" name="full-name" required={false} autoComplete="name" value={name} onChange={setName} />
            <PasswordPair pw={pw} setPw={setPw} pw2={pw2} setPw2={setPw2} />
          </Form>
        )
      )}
    </AuthLayout>
  )
}

export function ResetPassword({ query }: { query: URLSearchParams }) {
  const token = useOneTimeToken(query)
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [done, setDone] = useState(false)
  const [warn, setWarn] = useState<string | null>(null)
  const submit = friendly(async () => {
    mismatch(pw, pw2)
    await post('/auth/password/reset', { token, new_password: pw })
    setDone(true)
  }, () => setWarn('The passwords do not match.'))
  return (
    <AuthLayout title="Choose a new password">
      {!token && <Alert>This reset link is incomplete. Request a new one.</Alert>}
      {done ? (
        <Alert tone="success" testId="reset-done">
          Password updated and all sessions signed out. {SIGN_IN}
        </Alert>
      ) : (
        token && (
          <Form onSubmit={submit} submitLabel="Update password" testId="reset-form">
            {warn && <Alert>{warn}</Alert>}
            <PasswordPair pw={pw} setPw={setPw} pw2={pw2} setPw2={setPw2} />
          </Form>
        )
      )}
    </AuthLayout>
  )
}

export function VerifyEmail({ query }: { query: URLSearchParams }) {
  const token = useOneTimeToken(query)
  const [done, setDone] = useState(false)
  return (
    <AuthLayout title="Confirm your email address">
      {done ? (
        <Alert tone="success" testId="verify-done">
          Email confirmed. {SIGN_IN}
        </Alert>
      ) : token ? (
        <Form onSubmit={async () => { await post('/auth/verify-email', { token }); setDone(true) }} submitLabel="Confirm my email address">
          <p className="text-sm text-slate-600">Select the button to confirm this address belongs to you.</p>
        </Form>
      ) : (
        <Alert>This verification link is incomplete.</Alert>
      )}
    </AuthLayout>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  return (
    <AuthLayout title="Reset your password" footer={SIGN_IN}>
      {message ? (
        <Alert tone="info" testId="forgot-done">
          {message}
        </Alert>
      ) : (
        <Form
          onSubmit={async () => setMessage((await post<{ message: string }>('/auth/password/forgot', { email })).message)}
          submitLabel="Send reset link"
        >
          <Field label="Email address" name="email" type="email" autoComplete="email" value={email} onChange={setEmail} />
        </Form>
      )}
    </AuthLayout>
  )
}

export function Register() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [warn, setWarn] = useState<string | null>(null)
  const submit = friendly(async () => {
    mismatch(pw, pw2)
    setMessage((await post<{ message: string }>('/auth/register', { email, full_name: name, password: pw })).message)
  }, () => setWarn('The passwords do not match.'))
  return (
    <AuthLayout title="Create a researcher account" footer={SIGN_IN}>
      <p className="mb-4 text-sm text-slate-600">
        Registration gives no institutional access. An institution administrator must add you to an institution.
      </p>
      {message ? (
        <Alert tone="info" testId="register-done">
          {message}
        </Alert>
      ) : (
        <Form onSubmit={submit} submitLabel="Create account">
          {warn && <Alert>{warn}</Alert>}
          <Field label="Full name" name="full-name" autoComplete="name" value={name} onChange={setName} />
          <Field label="Email address" name="email" type="email" autoComplete="email" value={email} onChange={setEmail} />
          <PasswordPair pw={pw} setPw={setPw} pw2={pw2} setPw2={setPw2} />
        </Form>
      )}
    </AuthLayout>
  )
}
