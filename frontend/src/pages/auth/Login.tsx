import { useState } from 'react'
import { Alert, Field, Form } from '../../components/ui'
import { navigate } from '../../hooks/useHashRoute'
import { post } from '../../lib/http'
import type { MfaState } from '../../lib/types'
import { useSession } from '../../session'
import { AuthLayout } from './AuthLayout'

const ENDED: Record<string, string> = {
  session_expired: 'Your session expired. Sign in again to continue.',
  session_invalid: 'Your session is no longer valid (signed out elsewhere, or the account changed). Sign in again.',
  not_authenticated: 'Sign in to continue.',
}

export function Login() {
  const { refresh, endedReason } = useSession()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const submit = async () => {
    const r = await post<{ mfa: MfaState }>('/auth/login', { email, password })
    setPassword('')
    await refresh()
    navigate(r.mfa === 'required' ? '/mfa' : r.mfa === 'enrollment_required' ? '/mfa/enroll' : '/app')
  }
  return (
    <AuthLayout
      title="Sign in"
      footer={
        <span>
          New researcher? <a className="text-brand-700 hover:underline" href="#/register">Create an account</a>
        </span>
      }
    >
      {endedReason && (
        <div className="mb-4">
          <Alert tone="warn" testId="session-ended">
            {ENDED[endedReason] ?? ENDED.session_invalid}
          </Alert>
        </div>
      )}
      <Form onSubmit={submit} submitLabel="Sign in" testId="login-form">
        <Field label="Email address" name="email" type="email" autoComplete="username" value={email} onChange={setEmail} />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
        />
      </Form>
      <p className="mt-4 text-sm">
        <a className="text-brand-700 hover:underline" href="#/forgot-password">
          Forgot your password?
        </a>
      </p>
    </AuthLayout>
  )
}
