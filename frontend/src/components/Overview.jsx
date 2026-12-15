import { useStore } from '../lib/store.js'
import { percent } from '../lib/format.js'
import { Glass, Icon, Ring } from './ui.jsx'
import RichText, { Inline } from './RichText.jsx'

export default function Overview({ result }) {
  const setTab = useStore((s) => s.actions.setTab)
  const focusSource = useStore((s) => s.actions.focusSource)
  const report = result.report || {}
  const verification = result.verification || {}
  const synthesis = result.synthesis || {}
  const critique = result.critique || {}

  const keyFindings = report.key_findings?.length
    ? report.key_findings
    : (result.findings || []).map((finding) => finding.statement)

  return (
    <section className="overview">
      <Glass className="summary-card" sheen>
        <div className="kicker">Executive summary</div>
        <div className="summary-text">
          <RichText text={report.executive_summary || 'The brief is still being assembled.'} onCite={focusSource} />
        </div>

        {keyFindings.length ? (
          <div className="key-points">
            {keyFindings.slice(0, 6).map((finding, index) => (
              <div className="key-point" key={`${index}-${finding.slice(0, 24)}`}>
                <span className="idx">{String(index + 1).padStart(2, '0')}</span>
                <span>
                  <Inline text={finding} onCite={focusSource} />
                </span>
              </div>
            ))}
          </div>
        ) : null}

        <div className="run-actions" style={{ marginTop: '22px' }}>
          <button type="button" className="btn sm" onClick={() => setTab('report')}>
            <Icon name="file" size={14} /> Read full brief
          </button>
          <button type="button" className="btn ghost sm" onClick={() => setTab('evidence')}>
            <Icon name="layers" size={14} /> Inspect evidence
          </button>
          <span className="chip-static" style={{ marginLeft: 'auto' }}>
            {critique.confidence || '—'} confidence
          </span>
        </div>
      </Glass>

      <Glass className="verify-strip">
        <Ring value={verification.coverage || 0} label={percent(verification.coverage || 0)} />
        <div className="verify-copy">
          <span className="big">Quote-verified evidence</span>
          <span className="small">
            {verification.supported ?? 0} quotes matched their cited source verbatim
            {verification.partial ? `, ${verification.partial} partially` : ''}
            {verification.unsupported ? `, ${verification.unsupported} unverified` : ''}.
          </span>
        </div>
        <div className="verify-stats">
          <div className="vstat">
            <span className="n">{verification.claims_total ?? 0}</span>
            <span className="l">Claims</span>
          </div>
          <div className="vstat">
            <span className="n">{verification.distinct_domains ?? 0}</span>
            <span className="l">Domains</span>
          </div>
          <div className="vstat">
            <span className="n">{percent(verification.agreement || 0)}</span>
            <span className="l">Multi-domain</span>
          </div>
        </div>
      </Glass>

      <div className="overview-grid">
        <Glass className="card">
          <h3>Key themes</h3>
          <ul className="bullet-list">
            {(synthesis.key_themes || []).slice(0, 5).map((item) => (
              <li key={item}>{item}</li>
            ))}
            {!synthesis.key_themes?.length ? <li className="muted">No synthesis available.</li> : null}
          </ul>
        </Glass>

        <Glass className="card">
          <h3>Where sources disagree</h3>
          <ul className="bullet-list warn">
            {(synthesis.conflicts || []).slice(0, 5).map((item) => (
              <li key={item}>{item}</li>
            ))}
            {!synthesis.conflicts?.length ? <li className="muted">No material conflicts detected.</li> : null}
          </ul>
        </Glass>

        <Glass className="card">
          <h3>Gaps in the evidence</h3>
          <ul className="bullet-list bad">
            {(synthesis.gaps || []).slice(0, 5).map((item) => (
              <li key={item}>{item}</li>
            ))}
            {!synthesis.gaps?.length ? <li className="muted">No gaps recorded.</li> : null}
          </ul>
        </Glass>

        <Glass className="card">
          <h3>Recommended next moves</h3>
          <ul className="bullet-list ok">
            {(report.recommendations || []).slice(0, 5).map((item) => (
              <li key={item}>
                <Inline text={item} onCite={focusSource} />
              </li>
            ))}
            {!report.recommendations?.length ? <li className="muted">No recommendations.</li> : null}
          </ul>
        </Glass>
      </div>

      {critique.verdict || critique.justification ? (
        <Glass className="card">
          <h3>Critic's verdict</h3>
          <p style={{ fontSize: '14.5px', lineHeight: 1.6, color: 'var(--ink-soft)' }}>
            {critique.verdict || critique.justification}
          </p>
          {critique.justification && critique.verdict ? (
            <p style={{ fontSize: '12.5px', lineHeight: 1.6, color: 'var(--ink-dim)', marginTop: '8px' }}>
              {critique.justification}
            </p>
          ) : null}
        </Glass>
      ) : null}

      {result.warnings?.length ? (
        <div className="warning-list">
          {result.warnings.map((warning) => (
            <span key={warning}>⚠ {warning}</span>
          ))}
        </div>
      ) : null}
    </section>
  )
}
