import { useStore } from '../lib/store.js'
import { formatRelative, statusTone, truncate } from '../lib/format.js'
import { navigate } from '../lib/router.js'
import { Glass, Icon } from './ui.jsx'

export default function HistoryList({ limit = 12, compact = true }) {
  const history = useStore((s) => s.history)
  const runId = useStore((s) => s.runId)
  const openRun = useStore((s) => s.actions.openRun)
  const removeRun = useStore((s) => s.actions.removeRun)

  const items = history.slice(0, limit)

  function open(id) {
    navigate(`/run/${id}`)
    openRun(id)
  }

  return (
    <Glass className={`panel${compact ? ' tight' : ''}`}>
      <div className="panel-head">
        <span className="panel-title">Runs</span>
        <span className="spacer" />
        <a href="#/history" className="chip-static" style={{ height: 22 }}>
          All <Icon name="chevron" size={11} />
        </a>
      </div>

      {items.length === 0 ? (
        <div className="empty" style={{ padding: '22px 8px' }}>
          <span className="glyph"><Icon name="history" size={26} /></span>
          <span>No runs yet. Ask your first question.</span>
        </div>
      ) : (
        <div className="history-list">
          {items.map((item) => (
            <button
              key={item.run_id}
              type="button"
              className={`history-item${item.run_id === runId ? ' active' : ''}`}
              onClick={() => open(item.run_id)}
              title={item.question}
            >
              <span className="history-q">{truncate(item.question, 92)}</span>
              <span className="history-meta">
                <span className={`status-dot ${item.status}`} />
                <span>{item.depth}</span>
                <span>·</span>
                <span>{formatRelative(item.created_at)}</span>
                {item.confidence ? (
                  <span className={`badge tone-${statusTone(item.status)}`} style={{ marginLeft: 'auto' }}>
                    {item.confidence}
                  </span>
                ) : null}
                <span
                  role="button"
                  tabIndex={0}
                  className="history-delete"
                  title="Delete run"
                  onClick={(event) => {
                    event.stopPropagation()
                    removeRun(item.run_id)
                  }}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      event.stopPropagation()
                      removeRun(item.run_id)
                    }
                  }}
                >
                  <Icon name="x" size={12} />
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </Glass>
  )
}
