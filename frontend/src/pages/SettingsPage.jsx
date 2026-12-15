import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api.js'
import { useStore } from '../lib/store.js'
import { formatNumber } from '../lib/format.js'
import { Badge, Glass, Icon, Spinner } from '../components/ui.jsx'

const KIND_TONE = { openai: 'info', anthropic: 'medium', gemini: 'ok', cohere: 'muted', azure: 'info' }

function ProviderCard({ provider, index, result, testing, onTest }) {
  const isTesting = testing === provider.name
  const healthy = result ? result.ok : provider.available
  return (
    <Glass className="provider-card" sheen style={{ animationDelay: `${index * 70}ms` }}>
      <div className="provider-top">
        <span className="conn-dot" style={{ background: healthy ? 'var(--ok)' : 'var(--bad)', width: 9, height: 9 }} />
        <span className="provider-name">{provider.name}</span>
        <Badge tone={KIND_TONE[provider.kind] || 'muted'} plain>{provider.kind || 'openai'}</Badge>
        {provider.local ? <Badge tone="ok" plain>local</Badge> : null}
        <span className="provider-model">{provider.model}</span>
      </div>

      <div className="provider-meta">
        <span className="chip-static">{provider.base_url}</span>
        <span className="chip-static">{formatNumber(provider.calls || 0)} calls</span>
        <span className="chip-static">{formatNumber((provider.tokens_in || 0) + (provider.tokens_out || 0))} tokens</span>
        {provider.errors ? <span className="chip-static" style={{ color: 'var(--bad)' }}>{provider.errors} errors</span> : null}
      </div>

      {Object.keys(provider.models || {}).length ? (
        <div className="provider-meta">
          {Object.entries(provider.models).map(([agent, model]) => (
            <span key={agent} className="chip-static">{agent}: {model}</span>
          ))}
        </div>
      ) : null}

      {result ? (
        <div className={`test-result ${result.ok ? 'ok' : 'bad'}`} role="status">
          {result.ok ? (
            <>
              <Icon name="check" size={14} />
              <span>
                Healthy · generation {result.test?.latency_ms ?? '—'}ms
                {result.models_count ? ` · ${result.models_count} models listed` : ''}
              </span>
            </>
          ) : (
            <>
              <Icon name="alert" size={14} />
              <span>{result.error || 'Test failed'}</span>
            </>
          )}
          {result.models_sample?.length ? (
            <span className="test-models">{result.models_sample.join(' · ')}</span>
          ) : null}
        </div>
      ) : null}

      <div className="provider-actions">
        <button type="button" className="btn primary sm" onClick={() => onTest(provider.name)} disabled={isTesting}>
          {isTesting ? <Spinner size={13} /> : <Icon name="zap" size={13} />}
          {isTesting ? 'Testing…' : 'Test provider'}
        </button>
      </div>
    </Glass>
  )
}

export default function SettingsPage() {
  const notify = useStore((s) => s.actions.notify)
  const [providers, setProviders] = useState([])
  const [loading, setLoading] = useState(true)
  const [testing, setTesting] = useState(null)
  const [results, setResults] = useState({})
  const [error, setError] = useState(null)
  const [tor, setTor] = useState(null)
  const user = useStore((s) => s.user)
  const [pwCurrent, setPwCurrent] = useState('')
  const [pwNew, setPwNew] = useState('')
  const [pwBusy, setPwBusy] = useState(false)
  const [byok, setByok] = useState([])
  const [byokForm, setByokForm] = useState({ name: '', kind: 'openai', base_url: '', api_key: '', model: '' })
  const [byokBusy, setByokBusy] = useState(false)
  const [byokTesting, setByokTesting] = useState(null)
  const [byokResults, setByokResults] = useState({})

  const loadByok = useCallback(async () => {
    try {
      const data = await api.userProviders()
      setByok(data.providers || [])
    } catch { /* anonymous/misconfigured: section stays empty */ }
  }, [])

  useEffect(() => { loadByok() }, [loadByok])

  async function addByok(event) {
    event.preventDefault()
    setByokBusy(true)
    try {
      await api.createUserProvider(byokForm)
      notify('Provider key saved (encrypted)')
      setByokForm({ name: '', kind: 'openai', base_url: '', api_key: '', model: '' })
      await loadByok()
    } catch (err) {
      notify(err.message)
    } finally {
      setByokBusy(false)
    }
  }

  async function removeByok(id) {
    try {
      await api.deleteUserProvider(id)
      notify('Provider removed')
      await loadByok()
    } catch (err) { notify(err.message) }
  }

  async function testByok(id) {
    setByokTesting(id)
    try {
      const result = await api.testUserProvider(id)
      setByokResults((c) => ({ ...c, [id]: result }))
      notify(result.ok ? 'Provider healthy' : 'Provider test failed')
    } catch (err) {
      setByokResults((c) => ({ ...c, [id]: { ok: false, error: err.message } }))
    } finally {
      setByokTesting(null)
    }
  }

  async function changePassword(event) {
    event.preventDefault()
    setPwBusy(true)
    try {
      await api.changePassword(pwCurrent, pwNew)
      notify('Password changed')
      setPwCurrent(''); setPwNew('')
    } catch (err) {
      notify(err.message)
    } finally {
      setPwBusy(false)
    }
  }

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api.providers()
      setProviders(data.providers || [])
      setError(null)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    api.torStatus().then(setTor).catch(() => setTor(null))
  }, [])

  async function test(name) {
    setTesting(name)
    try {
      const result = await api.testProvider(name)
      setResults((current) => ({ ...current, [name]: result }))
      notify(result.ok ? `${name} is healthy` : `${name} failed its test`)
    } catch (err) {
      setResults((current) => ({ ...current, [name]: { ok: false, error: err.message } }))
      notify(`${name} test failed`)
    } finally {
      setTesting(null)
    }
  }

  const localProviders = providers.filter((p) => p.local)
  const cloudProviders = providers.filter((p) => !p.local)

  function section(title, blurb, list, offset = 0) {
    if (!list.length) return null
    return (
      <div key={title}>
        <h2 className="settings-h">{title}</h2>
        {blurb ? <p className="settings-sub" style={{ marginBottom: 12 }}>{blurb}</p> : null}
        <div className="provider-grid">
          {list.map((provider, i) => (
            <ProviderCard key={provider.name} provider={provider} index={offset + i}
                          result={results[provider.name]} testing={testing} onTest={test} />
          ))}
        </div>
      </div>
    )
  }

  return (
    <section className="settings-wrap">
      <div className="settings-head">
        <div>
          <div className="kicker">Settings</div>
          <h1 className="settings-title">Model providers</h1>
          <p className="settings-sub">
            Every configured LLM endpoint — cloud APIs and auto-discovered local runtimes
            (Ollama, LM Studio, vLLM, llama.cpp). Keys never leave the server env.
          </p>
        </div>
        <button type="button" className="btn sm" onClick={load} disabled={loading}>
          {loading ? <Spinner size={13} /> : <Icon name="history" size={13} />} Refresh
        </button>
      </div>

      {error ? (
        <Glass className="empty">
          <span className="glyph"><Icon name="alert" size={26} /></span>
          <span>{error}</span>
        </Glass>
      ) : null}

      {loading && !providers.length ? (
        <div className="provider-grid" aria-busy="true">
          {[0, 1].map((i) => <div key={i} className="skeleton" style={{ height: 150 }} />)}
        </div>
      ) : providers.length === 0 ? (
        <Glass className="empty" sheen>
          <span className="glyph"><Icon name="bot" size={26} /></span>
          <span>
            <strong>No providers configured or discovered.</strong>
            <br />
            Add a cloud key in <code className="inline-code">backend/.env</code> (
            <code className="inline-code">ANTHROPIC_API_KEY</code>,{' '}
            <code className="inline-code">GEMINI_API_KEY</code>,{' '}
            <code className="inline-code">GROQ_API_KEY</code>…), or start a local runtime —
            Ollama (<code className="inline-code">:11434</code>), LM Studio (
            <code className="inline-code">:1234</code>), vLLM (
            <code className="inline-code">:8000</code>) — and restart; locals are auto-discovered at boot.
          </span>
        </Glass>
      ) : (
        <>
          {section('Cloud providers', null, cloudProviders)}
          {section(
            'Local models',
            'Discovered on this machine at startup. Test one to list every model the runtime is serving.',
            localProviders, cloudProviders.length,
          )}
          {!localProviders.length ? (
            <Glass className="empty" style={{ padding: '28px 24px' }}>
              <span className="glyph"><Icon name="globe" size={26} /></span>
              <span>
                No local runtime answered on :11434 / :1234 / :8000 / :8080.
                Start Ollama or LM Studio and restart the server (or set{' '}
                <code className="inline-code">NEXUS_LOCAL_MODEL_SCAN=false</code> to skip scanning).
              </span>
            </Glass>
          ) : null}
        </>
      )}

      {user ? (
        <Glass className="provider-card" sheen>
          <div className="provider-top">
            <span className="provider-name">Account security</span>
            <Badge tone="info" plain>{user.email}</Badge>
          </div>
          <form className="login-form" onSubmit={changePassword}>
            <label className="field">
              <span>Current password</span>
              <input type="password" required value={pwCurrent} onChange={(e) => setPwCurrent(e.target.value)} autoComplete="current-password" />
            </label>
            <label className="field">
              <span>New password (8+ characters)</span>
              <input type="password" required minLength={8} value={pwNew} onChange={(e) => setPwNew(e.target.value)} autoComplete="new-password" />
            </label>
            <div className="provider-actions">
              <button type="submit" className="btn sm" disabled={pwBusy || !pwCurrent || pwNew.length < 8}>
                {pwBusy ? <Spinner size={13} /> : <Icon name="shield" size={13} />} Change password
              </button>
            </div>
          </form>
        </Glass>
      ) : null}

      <div>
        <h2 className="settings-h">Your keys (BYOK)</h2>
        <p className="settings-sub" style={{ marginBottom: 12 }}>
          Bring your own API key — encrypted at rest, never shown again, and used only for
          <em> your</em> runs (checked before the server's shared providers). Localhost URLs
          point at the server, not your own machine.
        </p>
        <div className="provider-grid">
          {byok.map((provider) => (
            <Glass key={provider.id} className="provider-card" sheen>
              <div className="provider-top">
                <span className="provider-name">{provider.name}</span>
                <Badge tone={KIND_TONE[provider.kind] || 'muted'} plain>{provider.kind}</Badge>
                <span className="provider-model">{provider.model}</span>
              </div>
              <div className="provider-meta">
                <span className="chip-static">{provider.base_url}</span>
                <span className="chip-static" title="Stored key hint (last 4 characters)">{provider.key_hint || 'no key'}</span>
              </div>
              {byokResults[provider.id] ? (
                <div className={`test-result ${byokResults[provider.id].ok ? 'ok' : 'bad'}`} role="status">
                  {byokResults[provider.id].ok
                    ? <><Icon name="check" size={14} /><span>Healthy · {byokResults[provider.id].models_count ?? 0} models listed</span></>
                    : <><Icon name="alert" size={14} /><span>{byokResults[provider.id].error || 'Test failed'}</span></>}
                </div>
              ) : null}
              <div className="provider-actions byok-actions">
                <button type="button" className="btn primary sm" onClick={() => testByok(provider.id)} disabled={byokTesting === provider.id}>
                  {byokTesting === provider.id ? <Spinner size={13} /> : <Icon name="zap" size={13} />} Test
                </button>
                <button type="button" className="btn ghost sm" onClick={() => removeByok(provider.id)}>
                  <Icon name="x" size={13} /> Remove
                </button>
              </div>
            </Glass>
          ))}
        </div>

        <Glass className="provider-card" sheen style={{ marginTop: 14 }}>
          <form className="login-form" onSubmit={addByok}>
            <div className="byok-grid">
              <label className="field"><span>Name</span>
                <input required value={byokForm.name} onChange={(e) => setByokForm({ ...byokForm, name: e.target.value })} placeholder="My router" />
              </label>
              <label className="field"><span>Kind</span>
                <select className="mode-select" value={byokForm.kind} onChange={(e) => setByokForm({ ...byokForm, kind: e.target.value })}>
                  <option value="openai">OpenAI-compatible</option>
                  <option value="anthropic">Anthropic</option>
                  <option value="gemini">Gemini</option>
                  <option value="cohere">Cohere</option>
                  <option value="azure">Azure OpenAI</option>
                </select>
              </label>
              <label className="field"><span>Base URL</span>
                <input required value={byokForm.base_url} onChange={(e) => setByokForm({ ...byokForm, base_url: e.target.value })} placeholder="https://router.example.com/v1" />
              </label>
              <label className="field"><span>Model</span>
                <input required value={byokForm.model} onChange={(e) => setByokForm({ ...byokForm, model: e.target.value })} placeholder="model-id" />
              </label>
              <label className="field byok-key"><span>API key</span>
                <input type="password" required value={byokForm.api_key} onChange={(e) => setByokForm({ ...byokForm, api_key: e.target.value })} placeholder="sk-…" autoComplete="off" />
              </label>
            </div>
            <div className="provider-actions">
              <button type="submit" className="btn primary sm" disabled={byokBusy || !byokForm.api_key}>
                {byokBusy ? <Spinner size={13} /> : <Icon name="key" size={13} />} Save encrypted key
              </button>
            </div>
          </form>
        </Glass>
      </div>

      <Glass className="provider-card" sheen>
        <div className="provider-top">
          <span className="conn-dot" style={{ background: tor?.onion_ready ? 'var(--ok)' : 'var(--warn)', width: 9, height: 9 }} />
          <span className="provider-name">Tor network</span>
          <Badge tone={tor?.onion_ready ? 'ok' : 'muted'} plain>{tor?.onion_ready ? 'onion ready' : 'not detected'}</Badge>
        </div>
        <p style={{ fontSize: 12.5, color: 'var(--ink-dim)', lineHeight: 1.55 }}>
          {tor?.configured
            ? `Proxy configured at ${tor.proxy}. ${tor.reachable ? 'The onion tier can fetch .onion pages.' : 'Nothing answered on that port — start Tor (or fix NEXUS_TOR_PROXY) to enable onion fetching.'}`
            : 'No proxy configured. Run Tor locally (port 9050/9150) and set NEXUS_TOR_PROXY=socks5://127.0.0.1:9050 to enable .onion fetching. The onion search index works without it; fetching does not.'}
        </p>
        {tor?.checked?.length ? (
          <div className="provider-meta">
            {tor.checked.map((c) => (
              <span key={`${c.host}:${c.port}`} className="chip-static">
                {c.host}:{c.port} {c.reachable ? '· reachable' : '· silent'}
              </span>
            ))}
          </div>
        ) : null}
      </Glass>
    </section>
  )
}
