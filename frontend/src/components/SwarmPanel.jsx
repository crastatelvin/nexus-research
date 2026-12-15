import { Badge, Glass, Icon } from './ui.jsx'

const ACTION_ICON = { search: 'search', fetch: 'download', retrieve: 'layers', finish: 'check' }

/**
 * Live view of the ReAct researcher swarm: one card per worker with its
 * current thought, action and step count, animated as events stream in.
 * Renders nothing until a swarm has actually been deployed.
 */
const DEPTH_WORKERS = { quick: 1, standard: 3, deep: 5, exhaustive: 8 }

export default function SwarmPanel({ swarm, active = false, depth = 'standard', agentStyle = '' }) {
  if (!swarm?.deployed || !swarm.workers?.length) {
    if (!active) return null
    const count = DEPTH_WORKERS[depth] || 3
    const isPipeline = (agentStyle || '') === 'pipeline'
    return (
      <Glass className="panel swarm-panel no-print" sheen>
        <div className="panel-head">
          <span className="panel-title">Agent swarm</span>
          <Badge tone="muted" plain>{isPipeline ? 'pipeline mode' : 'ReAct · standing by'}</Badge>
        </div>
        <p className="swarm-preview-text">
          {isPipeline
            ? 'Pipeline mode selected for this run — the fixed five-stage flow handles research without swarm workers.'
            : `${count} ReAct researcher(s) will deploy at the SCOUT stage: each observes the evidence pool, searches remaining tiers, fetches sources and hands findings to the supervisor. Every quote is still verifier-checked downstream.`}
        </p>
        {!isPipeline ? (
          <div className="swarm-ghosts" aria-hidden="true">
            {Array.from({ length: count }, (_, i) => (
              <span key={i} className="swarm-ghost" style={{ animationDelay: `${i * 160}ms` }}>
                <Icon name="bot" size={12} /> SWARM-{i + 1}
              </span>
            ))}
          </div>
        ) : null}
      </Glass>
    )
  }

  return (
    <Glass className="panel swarm-panel no-print" sheen>
      <div className="panel-head">
        <span className="panel-title">Agent swarm</span>
        <Badge tone={swarm.active ? 'info' : 'ok'} plain>
          {swarm.active ? `${swarm.active} active` : 'complete'}
        </Badge>
        {swarm.sourcesAdded ? (
          <span className="chip-static">+{swarm.sourcesAdded} sources</span>
        ) : null}
      </div>

      <div className="swarm-list">
        {swarm.workers.map((worker, index) => (
          <div
            key={worker.id}
            className="swarm-worker"
            data-status={worker.status}
            style={{ animationDelay: `${index * 60}ms` }}
          >
            <span className={`swarm-avatar${worker.status === 'running' ? ' live' : ''}`} aria-hidden="true">
              {worker.id.replace('SWARM-', '')}
            </span>
            <div className="swarm-body">
              <div className="swarm-row">
                <span className="swarm-name">{worker.id}</span>
                {worker.action ? (
                  <span className="chip-static swarm-action">
                    <Icon name={ACTION_ICON[worker.action] || 'spark'} size={11} />
                    {worker.action}
                  </span>
                ) : null}
                <span className="swarm-steps">{worker.steps} step{worker.steps === 1 ? '' : 's'}</span>
                {worker.status === 'error' ? <Badge tone="bad" plain>failed</Badge> : null}
              </div>
              {worker.objective ? <div className="swarm-objective">{worker.objective}</div> : null}
              {worker.status === 'running' && worker.thought ? (
                <div className="swarm-thought">“{worker.thought}”</div>
              ) : null}
              {worker.status !== 'running' && worker.summary ? (
                <div className="swarm-summary">{worker.summary}</div>
              ) : null}
              {worker.error ? <div className="swarm-error">{worker.error}</div> : null}
            </div>
          </div>
        ))}
      </div>
    </Glass>
  )
}
