import { useEffect, useState } from 'react'
import { api } from '../lib/api.js'
import { formatNumber, percent } from '../lib/format.js'
import { Badge, Glass, Icon, Spinner } from '../components/ui.jsx'
import RichText from '../components/RichText.jsx'

/** Public read-only view of a shared run (no account needed). */
export default function SharedPage({ token }) {
  const [run, setRun] = useState(null)
  const [state, setState] = useState('loading')

  useEffect(() => {
    let alive = true
    api.sharedRun(token)
      .then((data) => { if (alive) { setRun(data); setState('ok') } })
      .catch(() => { if (alive) setState('missing') })
    return () => { alive = false }
  }, [token])

  if (state === 'loading') {
    return (
      <section className="settings-wrap" aria-busy="true">
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}><Spinner size={18} /><span>Opening shared brief…</span></div>
        <div className="skeleton" style={{ height: 320 }} />
      </section>
    )
  }

  if (state === 'missing' || !run) {
    return (
      <section className="settings-wrap">
        <Glass className="empty" style={{ padding: '56px 24px' }}>
          <span className="glyph"><Icon name="alert" size={26} /></span>
          <span>This share link is invalid or has expired.</span>
          <a className="btn primary sm" href="#/">Open NEXUS</a>
        </Glass>
      </section>
    )
  }

  const result = run.result || {}
  const report = result.report || {}
  const verification = result.verification || {}

  return (
    <section className="settings-wrap">
      <Glass className="report-paper" sheen>
        <div className="run-head-top">
          <Badge tone="info" plain><Icon name="share" size={11} /> Shared brief</Badge>
          <span className="chip-static">{run.mode} mode</span>
          <span className="chip-static">{run.options?.depth} depth</span>
        </div>
        <h1 className="doc-title" style={{ marginTop: 12 }}>{report.title || run.question}</h1>
        <div className="doc-meta">
          <span>{result.sources?.length || 0} sources</span>
          <span>{percent(verification.coverage || 0)} grounded</span>
          <span>{result.critique?.confidence || '—'} confidence</span>
          <span>{formatNumber(result.metrics?.tokens_total || 0)} tokens</span>
        </div>

        {report.executive_summary ? (
          <section className="doc-section">
            <h2>Executive summary</h2>
            <RichText text={report.executive_summary} />
          </section>
        ) : null}

        {report.key_findings?.length ? (
          <section className="doc-section">
            <h2>Key findings</h2>
            <ol>{report.key_findings.map((f) => <li key={f}><RichText text={f} /></li>)}</ol>
          </section>
        ) : null}

        {report.conclusion ? (
          <section className="doc-section">
            <h2>Conclusion</h2>
            <RichText text={report.conclusion} />
          </section>
        ) : null}

        {result.sources?.length ? (
          <section className="doc-section">
            <h2>Sources</h2>
            <ul>
              {result.sources.map((s) => (
                <li key={s.id}>
                  <span>
                    <span className="cite">{s.id}</span> {s.title} —{' '}
                    <a className="link" href={s.url} target="_blank" rel="noreferrer noopener">{s.domain}</a>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </Glass>
    </section>
  )
}
