/** Pure derivations from the event log. Kept separate so they are cheap to test. */

export const STAGES = [
  { key: 'scout', name: 'SCOUT', blurb: 'Plan · search · read' },
  { key: 'analyst', name: 'ANALYST', blurb: 'Chunk · retrieve · extract' },
  { key: 'verifier', name: 'VERIFIER', blurb: 'Quote grounding' },
  { key: 'critic', name: 'CRITIC', blurb: 'Adversarial review' },
  { key: 'scribe', name: 'SCRIBE', blurb: 'Brief & citations' },
]

const AGENT_TO_STAGE = Object.fromEntries(STAGES.map((s) => [s.name, s.key]))
const TERMINAL = new Set(['complete', 'error', 'cancelled'])

export function agentStage(event) {
  if (event?.data?.stage) return event.data.stage
  return AGENT_TO_STAGE[event?.agent] || null
}

/** Insert an event, dedupe by seq, keep ascending order. */
export function mergeEvent(events, event) {
  if (!event || typeof event.seq !== 'number') return events
  if (events.length && events[events.length - 1].seq === event.seq) return events
  const next = events.slice()
  let low = 0
  let high = next.length
  while (low < high) {
    const mid = (low + high) >> 1
    if (next[mid].seq < event.seq) low = mid + 1
    else high = mid
  }
  if (next[low]?.seq === event.seq) return events
  next.splice(low, 0, event)
  return next
}

export function deriveStages(events) {
  const stages = Object.fromEntries(
    STAGES.map((stage) => [stage.key, { status: 'idle', message: '', fraction: 0, duration: null, tokens: null }]),
  )

  for (const event of events) {
    const key = agentStage(event)
    if (!key || !stages[key]) continue
    const stage = stages[key]
    switch (event.type) {
      case 'stage_started':
        stage.status = 'running'
        stage.message = 'Working…'
        break
      case 'stage_progress':
        stage.status = 'running'
        stage.message = event.message || stage.message
        if (typeof event.data?.fraction === 'number') stage.fraction = event.data.fraction
        break
      case 'stage_completed':
        stage.status = 'complete'
        stage.fraction = 1
        stage.message = event.message || 'Complete'
        if (event.data?.duration_ms != null) stage.duration = event.data.duration_ms
        if (event.data?.tokens_in != null || event.data?.tokens_out != null) {
          stage.tokens = (event.data.tokens_in || 0) + (event.data.tokens_out || 0)
        }
        break
      case 'stage_failed':
        stage.status = 'error'
        stage.message = event.message || 'Failed'
        if (event.data?.duration_ms != null) stage.duration = event.data.duration_ms
        break
      default:
    }
  }
  return stages
}

export function overallProgress(events, run) {
  if (run?.status === 'complete' || events.some((e) => e.type === 'complete')) return 1
  let progress = run?.progress || 0
  for (const event of events) {
    if (event.type === 'stage_completed' && typeof event.data?.progress === 'number') {
      progress = Math.max(progress, event.data.progress)
    }
    if (event.type === 'stage_started') {
      const index = STAGES.findIndex((s) => s.key === agentStage(event))
      const weights = [0, 0.3, 0.6, 0.68, 0.8]
      if (index >= 0) progress = Math.max(progress, weights[index])
    }
  }
  return Math.min(1, progress)
}

export function isTerminal(eventOrRun) {
  if (!eventOrRun) return false
  if ('seq' in eventOrRun) return TERMINAL.has(eventOrRun.type)
  return TERMINAL.has(eventOrRun.status)
}

export function stageLabel(status) {
  return {
    idle: 'Queued',
    running: 'Running',
    complete: 'Done',
    error: 'Failed',
  }[status] || status
}

export function aggregate(events, run) {
  const stages = deriveStages(events)
  const active = STAGES.find((s) => stages[s.key].status === 'running')
  return {
    stages,
    progress: overallProgress(events, run),
    activeStage: active?.name || (run?.stage ? run.stage.toUpperCase() : null),
    status: run?.status || (events.length ? 'running' : 'idle'),
  }
}
