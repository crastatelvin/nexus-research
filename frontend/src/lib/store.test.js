import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createStore } from './store.js'

const run = {
  run_id: 'run-1',
  question: 'Does X affect Y?',
  status: 'running',
  mode: 'demo',
  progress: 0,
  options: { depth: 'quick' },
  result: null,
}

const completeRun = {
  ...run,
  status: 'complete',
  progress: 1,
  result: {
    mode: 'demo',
    question: run.question,
    sources: [{ id: 'S1' }],
    findings: [],
    verification: { coverage: 1, claims_total: 1, supported: 1 },
    critique: { confidence: 'HIGH' },
  },
}

const events = [
  { seq: 1, type: 'run_started', agent: 'NEXUS', status: 'running', message: 'start', data: { question: run.question }, ts: '2026-01-01T00:00:00Z' },
  { seq: 2, type: 'stage_started', agent: 'SCOUT', status: 'running', message: 'scout', data: { stage: 'scout' }, ts: '2026-01-01T00:00:01Z' },
  { seq: 3, type: 'stage_completed', agent: 'SCOUT', status: 'complete', message: 'done', data: { stage: 'scout', progress: 0.3 }, ts: '2026-01-01T00:00:02Z' },
  { seq: 4, type: 'complete', agent: 'NEXUS', status: 'complete', message: 'complete', data: {}, ts: '2026-01-01T00:00:03Z' },
]

function makeClient(overrides = {}) {
  return {
    config: vi.fn(async () => ({ depths: ['quick'], llm_available: false })),
    listRuns: vi.fn(async () => []),
    createRun: vi.fn(async () => ({ run_id: 'run-1', status: 'queued' })),
    getRun: vi.fn(async () => run),
    events: vi.fn(async () => []),
    cancelRun: vi.fn(async () => ({ cancelled: true })),
    me: vi.fn(async () => ({ user: null, auth_mode: 'users' })),
    login: vi.fn(async (email) => ({ user: { id: 'u1', email, role: 'user' }, auth_mode: 'users' })),
    register: vi.fn(async (email) => ({ user: { id: 'u1', email, role: 'admin' }, auth_mode: 'users' })),
    logout: vi.fn(async () => ({ ok: true })),
    deleteRun: vi.fn(async () => ({ deleted: true })),
    ...overrides,
  }
}

function makeStorage() {
  const map = new Map()
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, value),
    removeItem: (key) => map.delete(key),
  }
}

function fakeStream(table = events) {
  return vi.fn(async (_runId, { onOpen, onEvent }) => {
    onOpen?.()
    for (const event of table) onEvent?.(event)
  })
}

describe('research store', () => {
  let client
  let nav
  let stream

  beforeEach(() => {
    client = makeClient()
    nav = vi.fn()
    stream = fakeStream()
    document.documentElement.dataset.theme = 'dark'
  })

  it('boots config and history', async () => {
    const store = createStore({ client, stream, nav, storage: makeStorage() })
    await store.boot()
    expect(store.get().booted).toBe(true)
    expect(store.get().config.depths).toEqual(['quick'])
    expect(client.listRuns).toHaveBeenCalled()
  })

  it('starts a run, follows events and lands on the completed result', async () => {
    client.getRun = vi.fn(async () => (store.get().events.length >= 4 ? completeRun : run))
    const store = createStore({ client, stream, nav, storage: makeStorage() })

    await store.start({ question: '  Does X affect Y?  ', depth: 'quick', mode: 'demo', tiers: ['surface'] })

    expect(client.createRun).toHaveBeenCalledWith(
      expect.objectContaining({ question: 'Does X affect Y?', depth: 'quick', mode: 'demo' }),
    )
    expect(nav).toHaveBeenCalledWith('/run/run-1')

    await vi.waitFor(() => expect(store.get().run?.status).toBe('complete'))
    const state = store.get()
    expect(state.run.result.verification.coverage).toBe(1)
    expect(state.events.map((e) => e.seq)).toEqual([1, 2, 3, 4])
    expect(state.connection).toBe('idle')
    expect(stream).toHaveBeenCalledTimes(1)
  })

  it('does not stream a finished run', async () => {
    client.getRun = vi.fn(async () => completeRun)
    client.events = vi.fn(async () => events)
    const store = createStore({ client, stream, nav, storage: makeStorage() })

    await store.openRun('run-1')
    expect(store.get().run.status).toBe('complete')
    expect(store.get().events).toHaveLength(4)
    expect(stream).not.toHaveBeenCalled()
  })

  it('cancels an active run', async () => {
    const store = createStore({ client, stream, nav, storage: makeStorage() })
    await store.openRun('run-1')
    await store.cancel()
    expect(client.cancelRun).toHaveBeenCalledWith('run-1')
  })

  it('focuses a source in the sources tab, and clears without moving tabs', async () => {
    client.getRun = vi.fn(async () => completeRun)
    const store = createStore({ client, stream, nav, storage: makeStorage() })
    await store.openRun('run-1')

    store.focusSource('S1')
    expect(store.get().tab).toBe('sources')
    expect(store.get().focusSource).toBe('S1')

    store.setTab('evidence')
    store.focusSource(null)
    expect(store.get().tab).toBe('evidence')
    expect(store.get().focusSource).toBeNull()
  })

  it('persists the theme choice', async () => {
    const storage = makeStorage()
    const store = createStore({ client, stream, nav, storage })
    await store.boot()
    const before = store.get().theme
    store.toggleTheme()
    expect(store.get().theme).not.toBe(before)
    expect(storage.getItem('nexus.theme')).toBe(store.get().theme)
    expect(document.documentElement.dataset.theme).toBe(store.get().theme)
  })

  it('logs in, tracks the user, and logs out cleanly', async () => {
    const store = createStore({ client, stream, nav, storage: makeStorage() })
    await store.boot()
    expect(store.get().authMode).toBe('users')
    expect(store.get().user).toBeNull()

    const result = await store.login('ada@example.com', 'correct horse')
    expect(result.ok).toBe(true)
    expect(store.get().user.email).toBe('ada@example.com')

    await store.logout()
    expect(store.get().user).toBeNull()
    expect(client.logout).toHaveBeenCalled()
    expect(nav).toHaveBeenLastCalledWith('/')
  })

  it('removes a run from history and clears it when open', async () => {
    client.getRun = vi.fn(async () => completeRun)
    client.listRuns = vi.fn(async () => [{ run_id: 'run-1', question: 'Q', status: 'complete' }])
    const store = createStore({ client, stream, nav, storage: makeStorage() })
    await store.boot()
    await store.openRun('run-1')
    await store.removeRun('run-1')

    expect(client.deleteRun).toHaveBeenCalledWith('run-1')
    expect(store.get().history).toHaveLength(0)
    expect(store.get().runId).toBeNull()
    expect(nav).toHaveBeenLastCalledWith('/')
  })
})
