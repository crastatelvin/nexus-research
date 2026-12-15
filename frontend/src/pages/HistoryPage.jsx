import { useStore } from '../lib/store.js'
import { formatRelative } from '../lib/format.js'
import { navigate } from '../lib/router.js'
import { Glass, Icon } from '../components/ui.jsx'

export default function HistoryPage() {
  const history = useStore((s) => s.history)
  const loading = useStore((s) => s.historyLoading)
  const runId = useStore((s) => s.runId)
  const openRun = useStore((s) => s.actions.openRun)
  const removeRun = useStore((s) => s.actions.removeRun)

  return (
    <section style={{ paddingTop: '28px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: '12px' }}>
        <h1 style={{ fontSize: 'clamp(28px, 4vw, 44px)', letterSpacing: '-0.035em', fontWeight: 660 }}>Runs</h1>
        <span className="chip-static">{history.length}</span>
        <span style={{ flex: 1 }} />
        <a className="btn sm" href="#/">
          <Icon name="spark" size={13} /> New research
        </a>
      </div>

      {loading && !history.length ? (
        <Glass className="empty">Loading runs…</Glass>
      ) : history.length === 0 ? (
        <Glass className="empty" style={{ padding: '64px 24px' }}>
          <span className="glyph">◌</span>
          <span>No runs yet.</span>
          <a className="btn primary sm" href="#/" style={{ marginTop: '10px' }}>Ask your first question</a>
        </Glass>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {history.map((item) => (
            <Glass
              key={item.run_id}
              as="div"
              className="panel"
              style={{ display: 'flex', alignItems: 'center', gap: '14px', flexWrap: 'wrap' }}
            >
              <span className={`status-dot ${item.status}`} style={{ width: 8, height: 8 }} />
              <button
                type="button"
                onClick={() => {
                  navigate(`/run/${item.run_id}`)
                  openRun(item.run_id)
                }}
                style={{ flex: 1, minWidth: '220px', textAlign: 'left' }}
              >
                <span style={{ fontSize: '14.5px', lineHeight: 1.4, display: 'block' }}>{item.question}</span>
                <span className="history-meta" style={{ marginTop: '6px' }}>
                  <span>{item.mode}</span>
                  <span>·</span>
                  <span>{item.depth}</span>
                  <span>·</span>
                  <span>{formatRelative(item.created_at)}</span>
                  {item.source_count ? (<><span>·</span><span>{item.source_count} sources</span></>) : null}
                  {item.error ? (<><span>·</span><span style={{ color: 'var(--bad)' }}>{item.error.slice(0, 80)}</span></>) : null}
                </span>
              </button>

              {item.confidence ? <span className="badge tone-medium">{item.confidence}</span> : null}
              {item.run_id === runId ? <span className="chip-static">open</span> : null}

              <button
                type="button"
                className="icon-btn"
                title="Delete run"
                onClick={() => removeRun(item.run_id)}
                style={{ width: 32, height: 32 }}
              >
                <Icon name="x" size={13} />
              </button>
            </Glass>
          ))}
        </div>
      )}
    </section>
  )
}
