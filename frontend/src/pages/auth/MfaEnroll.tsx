import { useEffect, useState } from 'react'
import { Alert, Button, ErrorState, Field, Form, Loading } from '../../components/ui'
import { navigate } from '../../hooks/useHashRoute'
import { post } from '../../lib/http'
import { useSession } from '../../session'
import { AuthLayout } from './AuthLayout'

interface Start {
  secret: string
  otpauth_uri: string
  qr_svg_data_uri: string
}

export function MfaEnroll() {
  const { refresh } = useSession()
  const [start, setStart] = useState<Start | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)

  useEffect(() => {
    post<Start>('/auth/mfa/enroll/start').then(setStart).catch(setError)
  }, [])

  const confirm = async () => {
    const r = await post<{ recovery_codes: string[] }>('/auth/mfa/enroll/confirm', { code })
    setCode('')
    setStart(null) // drop the secret from memory once confirmed
    setCodes(r.recovery_codes)
  }

  if (codes) {
    return (
      <AuthLayout title="Save your recovery codes">
        <Alert tone="warn">
          These codes are shown <strong>once</strong>. Each works a single time if you lose your authenticator. Store
          them somewhere safe and offline.
        </Alert>
        <ul className="my-4 grid grid-cols-2 gap-2 font-mono text-sm" data-testid="recovery-codes">
          {codes.map((c) => (
            <li key={c} className="rounded bg-slate-100 px-2 py-1 text-center">
              {c}
            </li>
          ))}
        </ul>
        <Button
          testId="codes-saved"
          onClick={() => {
            setCodes(null)
            void refresh().then(() => navigate('/app'))
          }}
        >
          I have saved these codes
        </Button>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout title="Set up two-step verification">
      <p className="mb-4 text-sm text-slate-600">
        Your role requires a second factor. Scan the QR code with an authenticator app (any TOTP app), then enter the
        6-digit code it shows.
      </p>
      {error !== null && <ErrorState error={error} />}
      {!start && error === null && <Loading />}
      {start && (
        <>
          <img src={start.qr_svg_data_uri} alt="QR code for your authenticator app" className="mx-auto h-48 w-48" />
          <details className="my-3 text-sm">
            <summary className="cursor-pointer text-slate-600">Can’t scan? Enter the key manually</summary>
            <code className="mt-2 block break-all rounded bg-slate-100 p-2" data-testid="totp-secret">
              {start.secret}
            </code>
          </details>
          <Form onSubmit={confirm} submitLabel="Confirm" testId="enroll-form">
            <Field
              label="Authentication code"
              name="code"
              autoComplete="one-time-code"
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={setCode}
            />
          </Form>
        </>
      )}
    </AuthLayout>
  )
}
