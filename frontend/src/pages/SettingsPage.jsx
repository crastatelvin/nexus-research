import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api.js'
import { useStore } from '../lib/store.js'
import { formatNumber } from '../lib/format.js'
import { Badge, Glass, Icon, Spinner } from '../components/ui.jsx'

const KIND_TONE = { openai: 'info', anthropic: 'medium', gemini: 'ok', cohere: 'muted', azure: 'info' }

export default function SettingsPage() {
  const notify = useStore((s) => s.actions.notify)
  const [providers, setProviders] = useState([])
  const [loading, setLoading] = useState(true)
  const [testing, setTesting] = useState(null)
  const [results, setResults] = useState({})
  const [error, setError] = useState(null)
  const [tor, setTor] = useState(null)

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

  return (
    <section className="settings-wrap">
      <div className="settings-head">
        <div>
          <div className="kicker">Settings</div>
          <h1 className="settings-title">Model providers</h1>
          <p className="settings-sub">
            Every configured LLM endpoint — OpenAI-compatible, Anthropic, Gemini, Cohere and Azure.
            Keys live only in server env vars and are never shown here.
          </p>
        </div>
        <button type="button" className="btn sm" onClick={load} disabled={loading}>
          {loading ? <Spinner size={13} /> : <Icon name="history" size={13} />} Refresh
        </button>
      </div>

      {error ? (
        <Glass className="empty">
          <span className="glyph">⚠</span>
          <span>{error}</span>
        </Glass>
      ) : null}

      {loading && !providers.length ? (
        <div className="provider-grid" aria-busy="true">
          {[0, 1].map((i) => <div key={i} className="skeleton" style={{ height: 150 }} />)}
        </div>
      ) : providers.length === 0 ? (
        <Glass className="empty" sheen>
          <span className="glyph">◇</span>
          <span>
            <strong>No providers configured.</strong>
            <br />
            The app is running in demo mode. Add a key in <code className="inline-code">backend/.env</code> — e.g.{' '}
            <code className="inline-code">ANTHROPIC_API_KEY</code>,{' '}
            <code className="inline-code">GEMINI_API_KEY</code>,{' '}
            <code className="inline-code">GROQ_API_KEY</code>, or a{' '}
            <code className="inline-code">NEXUS_PROVIDERS</code> JSON array — then restart the server.
          </span>
        </Glass>
      ) : (
        <div className="provider-grid">
          {providers.map((provider, index) => {
            const result = results[provider.name]
            const isTesting = testing === provider.name
            const healthy = result ? result.ok : provider.available
            return (
              <Glass
                key={provider.name}
                className="provider-card"
                sheen
                style={{ animationDelay: `${index * 70}ms` }}
              >
                <div className="provider-top">
                  <span className="conn-dot" style={{ background: healthy ? 'var(--ok)' : 'var(--bad)', width: 9, height: 9 }} />
                  <span className="provider-name">{provider.name}</span>
                  <Badge tone={KIND_TONE[provider.kind] || 'muted'} plain>{provider.kind || 'openai'}</Badge>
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
                  <button type="button" className="btn primary sm" onClick={() => test(provider.name)} disabled={isTesting}>
                    {isTesting ? <Spinner size={13} /> : <Icon name="zap" size={13} />}
                    {isTesting ? 'Testing…' : 'Test provider'}
                  </button>
                </div>
              </Glass>
            )
          })}
        </div>
      )}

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
