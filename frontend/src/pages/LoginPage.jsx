import { useState } from 'react'
import { useStore } from '../lib/store.js'
import { navigate } from '../lib/router.js'
import { Glass, Icon, Spinner } from '../components/ui.jsx'

export default function LoginPage() {
  const login = useStore((s) => s.actions.login)
  const register = useStore((s) => s.actions.register)
  const authBusy = useStore((s) => s.authBusy)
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
          <button type="button" role="tab" aria-selected={mode === 'register'}
                  className={mode === 'register' ? 'active' : ''} onClick={() => setMode('register')}>
            Create account
          </button>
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
