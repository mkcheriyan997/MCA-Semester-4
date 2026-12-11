import { useEffect } from 'react'
import { Logo } from './components/Logo'
import { Alert, Button, Loading } from './components/ui'
import { navigate, useHashRoute, type HashRoute } from './hooks/useHashRoute'
import { useSystemStatus } from './hooks/useSystemStatus'
import { AppShell } from './pages/app/AppShell'
import { Appointments, Audit, Committees, Members, Roles } from './pages/app/Institution'
import { KnowledgeJobs, KnowledgeRequirement, KnowledgeRequirements, KnowledgeSearch, KnowledgeSource, KnowledgeSources, KnowledgeVersion } from './pages/app/Knowledge'
import { Overview } from './pages/app/Overview'
import { Accounts, Diagnostics, Institutions, SecurityLog } from './pages/app/Platform'
import { Profile } from './pages/app/Profile'
import { StudyDetail, StudyList } from './pages/app/Studies'
import { Login } from './pages/auth/Login'
import { MfaEnroll } from './pages/auth/MfaEnroll'
import { MfaVerify } from './pages/auth/MfaVerify'
import { Activate, ForgotPassword, Register, ResetPassword, VerifyEmail } from './pages/auth/TokenPages'
import { Dashboard } from './pages/Dashboard'
import { Landing } from './pages/Landing'
import { SessionProvider, useSession } from './session'

function PublicStatus({ page, pollMs }: { page: 'home' | 'dashboard'; pollMs: number }) {
  const status = useSystemStatus(pollMs)
  return page === 'dashboard' ? <Dashboard status={status} /> : <Landing status={status} />
}

function CenteredMessage({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50 px-4">
      <Logo className="text-ink-900" />
      <div className="w-full max-w-md">{children}</div>
    </div>
  )
}

function NotFound() {
  return (
    <CenteredMessage>
      <Alert testId="page-not-found">
        This page does not exist. <a className="underline" href="#/">Go to the home page</a>.
      </Alert>
    </CenteredMessage>
  )
}

function AppPage({ route }: { route: HashRoute }) {
  const [, a, b, c] = route.segments // ['app', a, b, c]
  if (!a) return <Overview />
  if (a === 'profile') return <Profile />
  if (a === 'studies') return b ? <StudyDetail id={b} /> : <StudyList />
  if (a === 'i' && b) {
    if (c === 'members') return <Members id={b} />
    if (c === 'roles') return <Roles id={b} />
    if (c === 'committees') return <Committees id={b} />
    if (c === 'audit') return <Audit id={b} />
  }
  if (a === 'c' && b) return <Appointments committeeId={b} />
  if (a === 'kb') {
    const cur = route.path
    if (!b) return <KnowledgeSearch current={cur} />
    if (b === 'sources') return c ? <KnowledgeSource id={c} current={cur} /> : <KnowledgeSources current={cur} />
    if (b === 'versions' && c) return <KnowledgeVersion id={c} current={cur} />
    if (b === 'requirements') return c ? <KnowledgeRequirement reqId={c} current={cur} /> : <KnowledgeRequirements current={cur} />
    if (b === 'jobs') return <KnowledgeJobs current={cur} />
  }
  if (a === 'platform') {
    if (b === 'institutions') return <Institutions />
    if (b === 'accounts') return <Accounts />
    if (b === 'security') return <SecurityLog />
    if (b === 'diagnostics') return <Diagnostics />
  }
  return <Alert testId="page-not-found">This page does not exist.</Alert>
}

/** Guards the authenticated area: session -> MFA -> page. The server enforces the same rules. */
function AuthenticatedArea({ route }: { route: HashRoute }) {
  const { status, summary, refresh } = useSession()
  const mfa = summary?.mfa.state
  useEffect(() => {
    if (status === 'anonymous') navigate('/login')
    else if (mfa === 'required') navigate('/mfa')
    else if (mfa === 'enrollment_required') navigate('/mfa/enroll')
  }, [status, mfa])
  if (status === 'loading') return <CenteredMessage><Loading label="Checking your session…" /></CenteredMessage>
  if (status === 'unreachable')
    return (
      <CenteredMessage>
        <Alert testId="service-error">
          <p className="font-semibold">EthicLens is unreachable</p>
          <p>The service did not respond. Your work is not lost; try again shortly.</p>
        </Alert>
        <div className="mt-3">
          <Button variant="secondary" onClick={() => void refresh()}>
            Try again
          </Button>
        </div>
      </CenteredMessage>
    )
  if (status !== 'authenticated' || !summary || mfa === 'required' || mfa === 'enrollment_required') return null
  return (
    <AppShell current={route.path}>
      <AppPage route={route} />
    </AppShell>
  )
}

function RequireSession({ children }: { children: React.ReactNode }) {
  const { status } = useSession()
  useEffect(() => {
    if (status === 'anonymous') navigate('/login')
  }, [status])
  return status === 'authenticated' ? <>{children}</> : status === 'loading' ? <CenteredMessage><Loading /></CenteredMessage> : null
}

function Router({ pollMs }: { pollMs: number }) {
  const route = useHashRoute()
  const [first] = route.segments
  switch (first) {
    case undefined:
      return <PublicStatus page="home" pollMs={pollMs} />
    case 'dashboard':
      return <PublicStatus page="dashboard" pollMs={pollMs} />
    case 'login':
      return <Login />
    case 'register':
      return <Register />
    case 'forgot-password':
      return <ForgotPassword />
    case 'reset-password':
      return <ResetPassword query={route.query} />
    case 'activate':
      return <Activate query={route.query} />
    case 'verify-email':
      return <VerifyEmail query={route.query} />
    case 'mfa':
      return <RequireSession>{route.segments[1] === 'enroll' ? <MfaEnroll /> : <MfaVerify />}</RequireSession>
    case 'app':
      return <AuthenticatedArea route={route} />
    default:
      return <NotFound />
  }
}

export default function App({ pollMs = 30000 }: { pollMs?: number }) {
  return (
    <SessionProvider>
      <Router pollMs={pollMs} />
    </SessionProvider>
  )
}
