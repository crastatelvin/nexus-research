import { STAGES } from '../lib/derive.js'
import { formatDuration } from '../lib/format.js'
import { Glass } from './ui.jsx'

function metaFor(stage, state) {
  if (state.status === 'complete') {
    const duration = state.duration != null ? formatDuration(state.duration) : 'done'
    return state.tokens ? `${duration} · ${state.tokens} tokens` : duration
  }
  if (state.status === 'error') return state.message || 'Failed'
  if (state.status === 'running') return state.message || 'Working…'
  return stage.blurb
}

export default function StageRail({ stages }) {
  return (
    <Glass className="stage-rail no-print" role="list" aria-label="Pipeline stages">
      {STAGES.map((stage) => {
        const state = stages[stage.key]
        const meta = metaFor(stage, state)
        return (
          <div
            key={stage.key}
            className="stage"
            data-status={state.status}
            role="listitem"
            title={meta}
          >
            <div className="stage-top">
              <span className="stage-dot" />
              <span className="stage-name">{stage.name}</span>
            </div>
            <span className="stage-meta">{meta}</span>
            <div className="meter" style={{ '--value': `${Math.round((state.fraction || 0) * 100)}%` }}>
              <span />
            </div>
          </div>
        )
      })}
    </Glass>
  )
}
