import { useEffect, useState } from 'react'
import { api } from '../lib/api.js'
import { percent } from '../lib/format.js'
import { Glass, Icon, Spinner } from '../components/ui.jsx'
import RichText from '../components/RichText.jsx'

function Column({ run, side }) {
  if (!run) return <Glass className="empty"><span>Run unavailable.</span></Glass>
  const result = run.result || {}
  const report = result.report || {}
  const verification = result.verification || {}
  return (
    <Glass className="compare-col" sheen>
      <div className="compare-head">
        <span className="chip-static">{side}</span>
        <span className="chip-static">{run.mode} · {run.options?.depth}</span>
        <span className={`badge tone-${run.status === 'complete' ? 'ok' : 'muted'}`}>{run.status}</span>
      </div>
      <h2 className="compare-q">{run.question}</h2>
      <div className="compare-stats">
        <div className="vstat"><span className="n">{result.sources?.length || 0}</span><span className="l">Sources</span></div>
        <div className="vstat"><span className="n">{percent(verification.coverage || 0)}</span><span className="l">Grounded</span></div>
        <div className="vstat"><span className="n">{result.critique?.confidence || '—'}</span><span className="l">Confidence</span></div>
      </div>
      {report.executive_summary ? (
        <div className="compare-summary">
          <RichText text={report.executive_summary} />
        </div>
      ) : <p className="muted">No brief produced.</p>}
      {report.key_findings?.length ? (
        <>
          <h3 className="compare-h">Key findings</h3>
          <ul className="bullet-list">
            {report.key_findings.slice(0, 6).map((finding) => <li key={finding}><span>{finding}</span></li>)}
          </ul>
        </>
      ) : null}
      <a className="btn sm" href={`#/run/${run.run_id}`} style={{ marginTop: 14 }}>
        <Icon name="arrow" size={13} /> Open full run
      </a>
    </Glass>
  )
}

export default function ComparePage({ id, other }) {
  const [left, setLeft] = useState(null)
  const [right, setRight] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    Promise.all([
      api.getRun(id).catch(() => null),
      api.getRun(other).catch(() => null),
    ]).then(([a, b]) => {
      if (!alive) return
      setLeft(a); setRight(b); setLoading(false)
    })
    return () => { alive = false }
  }, [id, other])

  if (loading) {
    return (
      <section className="settings-wrap" aria-busy="true">
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}><Spinner size={18} /><span>Loading both runs…</span></div>
        <div className="skeleton" style={{ height: 380 }} />
      </section>
    )
  }

  return (
    <section className="settings-wrap">
      <div className="settings-head">
        <div>
          <div className="kicker">Compare</div>
          <h1 className="settings-title">Side by side</h1>
        </div>
        <a className="btn sm" href="#/history"><Icon name="history" size={13} /> All runs</a>
      </div>
      <div className="compare-grid">
        <Column run={left} side="Run A" />
        <Column run={right} side="Run B" />
      </div>
    </section>
  )
}
