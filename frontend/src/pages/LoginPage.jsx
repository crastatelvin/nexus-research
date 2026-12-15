import { useState } from 'react'
import { useStore } from '../lib/store.js'
import { navigate } from '../lib/router.js'
import { setApiKey } from '../lib/api.js'
import { Glass, Icon, Spinner } from '../components/ui.jsx'

export default function LoginPage() {
  const login = useStore((s) => s.actions.login)
  const register = useStore((s) => s.actions.register)
  const authBusy = useStore((s) => s.authBusy)
  const authMode = useStore((s) => s.authMode)
  const registrationOpen = useStore((s) => s.registrationOpen)
  const config = useStore((s) => s.config)
  const mode2 = authMode || config?.auth_mode || null
  const [apiKeyInput, setApiKeyInput] = useState('')
  const [mode, setMode] = useState('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState(null)

  async function submit(event) {
    event.preventDefault()
    setError(null)
    const result = mode === 'signin'
      ? await login(email.trim(), password)
      : await register(email.trim(), password, name.trim())
    if (result.ok) navigate('/')
    else setError(result.error)
  }

  if (mode2 === 'off') {
    return (
      <section className="login-wrap">
        <Glass className="login-card" sheen>
          <div className="login-mark" aria-hidden="true"><Icon name="shield" size={22} /></div>
          <h1 className="login-title">Local mode</h1>
          <p className="login-sub">
            Accounts are disabled on this server (<code className="inline-code">NEXUS_AUTH_MODE=off</code>),
            so no sign-in is needed — everything stays on this machine.
          </p>
          <p className="login-sub">
            To enable accounts, restart the server with{' '}
            <code className="inline-code">NEXUS_AUTH_MODE=users</code> in{' '}
            <code className="inline-code">backend/.env</code>, then reload this page:
            the first account you register becomes the admin.
          </p>
          <a className="btn primary login-submit" href="#/">Back to research</a>
        </Glass>
      </section>
    )
  }

  if (mode2 === 'shared') {
    return (
      <section className="login-wrap">
        <Glass className="login-card" sheen>
          <div className="login-mark" aria-hidden="true"><Icon name="key" size={22} /></div>
          <h1 className="login-title">API key access</h1>
          <p className="login-sub">This server is protected by one shared API key. Paste it once — it stays in this browser only.</p>
          <form className="login-form" onSubmit={(e) => { e.preventDefault(); setApiKey(apiKeyInput.trim()); window.location.reload() }}>
            <label className="field">
              <span>API key</span>
              <input type="password" value={apiKeyInput} onChange={(e) => setApiKeyInput(e.target.value)}
                     placeholder="Paste server API key" autoComplete="off" />
            </label>
            <button type="submit" className="btn primary login-submit" disabled={!apiKeyInput.trim()}>
              <Icon name="key" size={15} /> Save key &amp; continue
            </button>
          </form>
          <p className="login-foot">Switch to per-user accounts any time with <code className="inline-code">NEXUS_AUTH_MODE=users</code>.</p>
        </Glass>
      </section>
    )
  }

  return (
    <section className="login-wrap">
      <Glass className="login-card" sheen>
        <div className="login-mark" aria-hidden="true"><span>N</span></div>
        <div className="kicker" style={{ textAlign: 'center' }}>NEXUS Research</div>
        <h1 className="login-title">{mode === 'signin' ? 'Welcome back' : 'Create your account'}</h1>
        <p className="login-sub">
          {mode === 'signin'
            ? 'Sign in to see your research history and runs.'
            : 'Your runs, projects and provider keys stay scoped to your account.'}
        </p>

        <div className="segmented login-tabs" role="tablist" aria-label="Account mode">
          <button type="button" role="tab" aria-selected={mode === 'signin'}
                  className={mode === 'signin' ? 'active' : ''} onClick={() => setMode('signin')}>
            Sign in
          </button>
          {registrationOpen !== false ? (
            <button type="button" role="tab" aria-selected={mode === 'register'}
                    className={mode === 'register' ? 'active' : ''} onClick={() => setMode('register')}>
              Create account
            </button>
          ) : null}
        </div>

        <form onSubmit={submit} className="login-form">
          {mode === 'register' ? (
            <label className="field">
              <span>Display name</span>
              <input value={name} onChange={(e) => setName(e.target.value)}
                     placeholder="Ada Lovelace" autoComplete="name" />
            </label>
          ) : null}
          <label className="field">
            <span>Email</span>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
                   placeholder="you@example.com" autoComplete="email" />
          </label>
          <label className="field">
            <span>Password</span>
            <input type="password" required minLength={mode === 'register' ? 8 : 1}
                   value={password} onChange={(e) => setPassword(e.target.value)}
                   placeholder={mode === 'register' ? 'At least 8 characters' : 'Your password'}
                   autoComplete={mode === 'register' ? 'new-password' : 'current-password'} />
          </label>

          {error ? (
            <div className="error-banner" role="alert">
              <Icon name="alert" size={15} /> <span>{error}</span>
            </div>
          ) : null}

          <button type="submit" className="btn primary login-submit" disabled={authBusy || !email.trim() || !password}>
            {authBusy ? <Spinner size={15} /> : <Icon name={mode === 'signin' ? 'arrow' : 'spark'} size={15} />}
            {authBusy ? 'One moment…' : mode === 'signin' ? 'Sign in' : 'Create account'}
          </button>
        </form>

        <p className="login-foot">Sessions are revocable server-side cookies. Signing out instantly invalidates this device.</p>
      </Glass>
    </section>
  )
}
