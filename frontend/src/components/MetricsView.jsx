import { useStore } from '../lib/store.js'
import { formatDuration, formatNumber, percent, titleCase } from '../lib/format.js'
import { Glass } from './ui.jsx'

function Metric({ value, label, sub }) {
  return (
    <Glass className="metric">
      <span className="v">{value}</span>
      <span className="l">{label}</span>
      {sub ? <span className="sub">{sub}</span> : null}
    </Glass>
  )
}

export default function MetricsView({ result }) {
  const config = useStore((s) => s.config)
  const metrics = result.metrics || {}
  const verification = result.verification || {}
  const stages = metrics.stages || []

  return (
    <>
      <div className="metric-grid">
        <Metric value={formatNumber(metrics.sources_found)} label="Sources found" sub={`${metrics.sources_fetched} fully read`} />
        <Metric value={formatNumber(metrics.passages)} label="Passages" sub="chunked & indexed" />
        <Metric value={formatNumber(metrics.claims)} label="Claims" sub={`${percent(verification.coverage || 0)} grounded`} />
        <Metric value={formatNumber(metrics.tokens_total)} label="Tokens" sub={`${formatNumber(metrics.tokens_in)} in / ${formatNumber(metrics.tokens_out)} out`} />
        <Metric value={formatDuration(metrics.wall_ms)} label="Wall time" sub={`${metrics.llm_calls || 0} model call${metrics.llm_calls === 1 ? '' : 's'}`} />
        <Metric value={formatNumber(metrics.search_queries)} label="Queries" sub={`${(metrics.engines_used || []).length} engine${(metrics.engines_used || []).length === 1 ? '' : 's'}`} />
      </div>

      <Glass className="table-wrap">
        <h3 className="panel-title" style={{ display: 'block', marginBottom: '10px' }}>Stage ledger</h3>
        <table className="data-table">
          <thead>
            <tr>
              <th>Stage</th>
              <th>Status</th>
              <th className="num">Duration</th>
              <th className="num">Tokens</th>
              <th className="num">Sources</th>
              <th className="num">Findings</th>
            </tr>
          </thead>
          <tbody>
            {stages.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ textAlign: 'center', color: 'var(--ink-faint)' }}>
                  No stage metrics recorded.
                </td>
              </tr>
            ) : (
              stages.map((stage) => (
                <tr key={stage.stage}>
                  <td style={{ textTransform: 'uppercase', letterSpacing: '0.06em', fontSize: '11.5px' }}>
                    {stage.stage}
                  </td>
                  <td>{titleCase(stage.status)}</td>
                  <td className="num">{formatDuration(stage.duration_ms)}</td>
                  <td className="num">{formatNumber((stage.tokens_in || 0) + (stage.tokens_out || 0))}</td>
                  <td className="num">{stage.detail?.sources ?? '—'}</td>
                  <td className="num">{stage.detail?.findings ?? '—'}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </Glass>

      <div className="overview-grid" style={{ marginTop: '16px' }}>
        <Glass className="card">
          <h3>Engines</h3>
          <div className="source-meta">
            {(metrics.engines_used || []).map((engine) => (
              <span key={engine} className="chip-static">{engine}</span>
            ))}
            {!metrics.engines_used?.length ? <span className="muted">No engines ran.</span> : null}
          </div>
          <h3 style={{ marginTop: '16px' }}>LLM</h3>
          <p style={{ fontSize: '12.5px', color: 'var(--ink-dim)', lineHeight: 1.6 }}>
            {metrics.llm_calls || 0} calls · {metrics.llm_failures || 0} failures · {metrics.cache_hits || 0} cache hits
            {config?.providers?.length ? ` · ${config.providers.map((p) => p.name).join(', ')}` : ''}
          </p>
        </Glass>

        <Glass className="card">
          <h3>Verification</h3>
          <table className="data-table">
            <tbody>
              <tr><td>Claims checked</td><td className="num">{verification.claims_total ?? 0}</td></tr>
              <tr><td>Supported</td><td className="num">{verification.supported ?? 0}</td></tr>
              <tr><td>Partial</td><td className="num">{verification.partial ?? 0}</td></tr>
              <tr><td>Unsupported</td><td className="num">{verification.unsupported ?? 0}</td></tr>
              <tr><td>Distinct domains</td><td className="num">{verification.distinct_domains ?? 0}</td></tr>
              <tr><td>Multi-domain support</td><td className="num">{percent(verification.agreement || 0)}</td></tr>
            </tbody>
          </table>
        </Glass>
      </div>
    </>
  )
}
