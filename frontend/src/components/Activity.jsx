import { useMemo } from 'react'
import { formatClock } from '../lib/format.js'
import { Glass, Icon } from './ui.jsx'

const DOT = {
  SCOUT: 'S',
  ANALYST: 'A',
  VERIFIER: 'V',
  CRITIC: 'C',
  SCRIBE: 'W',
  NEXUS: 'N',
}

function statusOf(event) {
  if (event.type === 'stage_failed' || event.type === 'error') return 'error'
  if (event.type === 'complete' || event.type === 'stage_completed' || event.type === 'source_fetched') return 'complete'
  if (event.type === 'source_skipped') return 'info'
  if (event.type === 'cancelled') return 'error'
  return 'running'
}

export default function Activity({ events, limit = 70 }) {
  const items = useMemo(() => events.slice(-limit).reverse(), [events, limit])

  return (
    <Glass className="panel no-print">
      <div className="panel-head">
        <span className="panel-title">Live trace</span>
        <span className="spacer" />
        <span className="chip-static" style={{ height: 20 }}>{events.length} events</span>
      </div>

      {items.length === 0 ? (
        <div className="empty" style={{ padding: '26px 8px' }}>
          <span className="glyph"><Icon name="spark" size={26} /></span>
          <span>Events appear here as the crew works.</span>
        </div>
      ) : (
        <div className="feed">
          {items.map((event) => {
            const status = statusOf(event)
            const key = `${event.seq}-${event.type}`
            return (
              <div className="feed-item" key={key} data-status={status}>
                <span className="feed-dot">{DOT[event.agent] || '·'}</span>
                <div className="feed-body">
                  <div className="feed-line">
                    <span className="feed-agent">{event.agent}</span>
                    <span className="feed-time">{formatClock(event.ts)}</span>
                  </div>
                  <div className="feed-message">{event.message}</div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </Glass>
  )
}
