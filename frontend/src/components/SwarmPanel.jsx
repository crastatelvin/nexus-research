import { Badge, Glass, Icon } from './ui.jsx'

const ACTION_ICON = { search: 'search', fetch: 'download', retrieve: 'layers', finish: 'check' }

/**
 * Live view of the ReAct researcher swarm: one card per worker with its
 * current thought, action and step count, animated as events stream in.
 * Renders nothing until a swarm has actually been deployed.
 */
export default function SwarmPanel({ swarm }) {
  if (!swarm?.deployed || !swarm.workers?.length) return null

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
