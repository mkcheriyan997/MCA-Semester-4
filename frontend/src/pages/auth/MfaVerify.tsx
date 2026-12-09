import { useState } from 'react'
import { Button, Field, Form } from '../../components/ui'
import { navigate } from '../../hooks/useHashRoute'
import { post } from '../../lib/http'
import { useSession } from '../../session'
import { AuthLayout } from './AuthLayout'

export function MfaVerify() {
  const { refresh, logout } = useSession()
  const [code, setCode] = useState('')
  const [useRecovery, setUseRecovery] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const submit = async () => {
    const r = await post<{ recovery_codes_remaining: number | null }>(
      '/auth/mfa/verify',
      useRecovery ? { recovery_code: code } : { code },
    )
    setCode('')
    if (r.recovery_codes_remaining !== null) setNotice(`${r.recovery_codes_remaining} recovery codes remain.`)
    await refresh()
    navigate('/app')
  }
  return (
    <AuthLayout title="Two-step verification">
      <p className="mb-4 text-sm text-slate-600">
        {useRecovery
          ? 'Enter one of your single-use recovery codes.'
          : 'Enter the 6-digit code from your authenticator app.'}
      </p>
      {notice && <p className="mb-2 text-sm">{notice}</p>}
      <Form onSubmit={submit} submitLabel="Verify" testId="mfa-form">
        <Field
          label={useRecovery ? 'Recovery code' : 'Authentication code'}
          name="code"
          autoComplete="one-time-code"
          inputMode={useRecovery ? 'text' : 'numeric'}
          maxLength={useRecovery ? 24 : 6}
          value={code}
          onChange={setCode}
        />
      </Form>
      <div className="mt-4 flex justify-between">
        <Button variant="link" onClick={() => setUseRecovery((v) => !v)}>
          {useRecovery ? 'Use authenticator code' : 'Use a recovery code'}
        </Button>
        <Button variant="link" onClick={() => void logout().then(() => navigate('/login'))}>
          Cancel and sign out
        </Button>
      </div>
    </AuthLayout>
  )
}
