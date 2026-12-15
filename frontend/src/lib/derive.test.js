import { describe, expect, it } from 'vitest'
import { deriveStages, deriveSwarm, mergeEvent, overallProgress, isTerminal, agentStage } from './derive.js'

const event = (seq, type, extra = {}) => ({
  seq,
  type,
  agent: extra.agent || 'NEXUS',
  status: extra.status || 'running',
  message: extra.message || '',
  ts: '2026-01-01T00:00:00Z',
  data: extra.data || {},
})

describe('mergeEvent', () => {
  it('keeps events ordered by seq', () => {
    let events = []
    events = mergeEvent(events, event(3, 'stage_started'))
    events = mergeEvent(events, event(1, 'run_started'))
    events = mergeEvent(events, event(2, 'stage_progress'))
    expect(events.map((e) => e.seq)).toEqual([1, 2, 3])
  })

  it('drops duplicates', () => {
    let events = mergeEvent([], event(1, 'run_started'))
    events = mergeEvent(events, event(1, 'run_started'))
    expect(events).toHaveLength(1)
  })

  it('ignores events without a numeric seq', () => {
    expect(mergeEvent([], { type: 'x' })).toEqual([])
  })
})

describe('deriveStages', () => {
  it('walks a stage through running to complete', () => {
    const events = [
      event(1, 'stage_started', { agent: 'SCOUT', data: { stage: 'scout' } }),
      event(2, 'stage_progress', { agent: 'SCOUT', data: { fraction: 0.4 } }),
      event(3, 'stage_completed', {
        agent: 'SCOUT',
        status: 'complete',
        data: { stage: 'scout', duration_ms: 1200, tokens_in: 10, tokens_out: 20 },
      }),
    ]
    const stages = deriveStages(events)
    expect(stages.scout.status).toBe('complete')
    expect(stages.scout.duration).toBe(1200)
    expect(stages.scout.tokens).toBe(30)
    expect(stages.analyst.status).toBe('idle')
  })

  it('marks failed stages as errors', () => {
    const stages = deriveStages([event(1, 'stage_failed', { agent: 'CRITIC', data: { stage: 'critic' } })])
    expect(stages.critic.status).toBe('error')
  })

  it('maps agents to stages when data is missing', () => {
    expect(agentStage({ agent: 'VERIFIER', data: {} })).toBe('verifier')
    expect(agentStage({ agent: 'NEXUS', data: {} })).toBeNull()
  })
})

describe('progress and terminal state', () => {
  it('uses the furthest completed stage', () => {
    const events = [
      event(1, 'stage_completed', { agent: 'SCOUT', data: { progress: 0.3 } }),
      event(2, 'stage_completed', { agent: 'ANALYST', data: { progress: 0.6 } }),
    ]
    expect(overallProgress(events, null)).toBeCloseTo(0.6)
  })

  it('reaches one on completion', () => {
    expect(overallProgress([event(1, 'complete')], { status: 'running' })).toBe(1)
  })

  it('detects terminal events and runs', () => {
    expect(isTerminal(event(1, 'complete'))).toBe(true)
    expect(isTerminal({ status: 'complete' })).toBe(true)
    expect(isTerminal({ status: 'running' })).toBe(false)
  })
})

describe('deriveSwarm', () => {
  it('tracks workers through spawn, steps, handoff and finish', () => {
    const events = [
      event(1, 'swarm_started', { agent: 'SCOUT', data: { workers: 1 } }),
      event(2, 'agent_spawned', { agent: 'SWARM-1', data: { worker: 'SWARM-1', objective: 'Risks?' } }),
      event(3, 'swarm_step', { agent: 'SWARM-1', data: { worker: 'SWARM-1', step: 2, thought: 'searching', action: 'search', detail: 'risks evidence' } }),
      event(4, 'agent_handoff', { agent: 'SWARM-1', data: { worker: 'SWARM-1', to: 'SCOUT', summary: 'covered' } }),
      event(5, 'agent_finished', { agent: 'SWARM-1', status: 'complete', data: { worker: 'SWARM-1', steps: 3, sources_added: ['S9'] } }),
    ]
    const swarm = deriveSwarm(events)
    expect(swarm.deployed).toBe(true)
    expect(swarm.workers).toHaveLength(1)
    expect(swarm.workers[0].status).toBe('complete')
    expect(swarm.workers[0].thought).toBe('searching')
    expect(swarm.workers[0].sourcesAdded).toBe(1)
    expect(swarm.active).toBe(0)
  })

  it('is empty before deployment', () => {
    expect(deriveSwarm([]).deployed).toBe(false)
  })
})
