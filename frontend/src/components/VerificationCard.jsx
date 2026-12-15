import { useMemo } from 'react'
import { percent } from '../lib/format.js'
import { Glass, Ring } from './ui.jsx'

export default function VerificationCard({ result, progress, events, warnings }) {
  const live = useMemo(() => {
    const fetched = events.filter((event) => event.type === 'source_fetched').length
    const verified = events.filter((event) => event.type === 'stage_completed' && event.agent === 'VERIFIER').length
    return { fetched, verified }
  }, [events])

  if (!result) {
    return (
      <Glass className="panel verify-strip" style={{ padding: '18px' }}>
        <Ring value={progress} size="sm" label={percent(progress)} />
        <div className="verify-copy">
          <span className="big">Gathering evidence</span>
          <span className="small">
            {live.fetched} source{live.fetched === 1 ? '' : 's'} read
            {live.verified ? ' · quotes being checked' : ''}
          </span>
        </div>
      </Glass>
    )
  }

  const verification = result.verification || {}
  const coverage = verification.coverage || 0

  return (
    <Glass className="panel verify-strip no-print" style={{ padding: '18px', flexDirection: 'column', alignItems: 'stretch', gap: '14px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
        <Ring value={coverage} label={percent(coverage)} />
        <div className="verify-copy">
          <span className="big">Grounding coverage</span>
          <span className="small">
            {verification.supported ?? 0} of {verification.claims_total ?? 0} quotes located in the cited source.
          </span>
        </div>
      </div>

      <div className="verify-stats" style={{ marginLeft: 0, justifyContent: 'space-between' }}>
        <div className="vstat">
          <span className="n">{verification.supported ?? 0}</span>
          <span className="l">Verified</span>
        </div>
        <div className="vstat">
          <span className="n">{verification.partial ?? 0}</span>
          <span className="l">Partial</span>
        </div>
        <div className="vstat">
          <span className="n">{verification.unsupported ?? 0}</span>
          <span className="l">Unverified</span>
        </div>
        <div className="vstat">
          <span className="n">{verification.distinct_domains ?? 0}</span>
          <span className="l">Domains</span>
        </div>
      </div>

      {warnings?.length ? (
        <div className="warning-list" style={{ padding: '10px 12px', fontSize: '11.5px' }}>
          {warnings.slice(0, 3).map((warning) => (
            <span key={warning}>{warning}</span>
          ))}
        </div>
      ) : null}
    </Glass>
  )
}
