/**
 * One external store, one subscription per component, no provider churn.
 *
 * The stream loop is deliberately boring: connect, replay from the last seq,
 * apply events in order, reconnect with jittered backoff, fall back to polling,
 * and stop on the terminal event. Every failure is visible in `connection`.
 */
import { useMemo, useSyncExternalStore } from 'react'
import { api, downloadExport, setSessionToken } from './api.js'
import { aggregate, isTerminal, mergeEvent } from './derive.js'
import { openEventStream } from './sse.js'
import { navigate } from './router.js'

const THEME_KEY = 'nexus.theme'
const MAX_EVENTS = 400
const TERMINAL = new Set(['complete', 'error', 'cancelled'])

const initialState = {
  booted: false,
  config: null,
  history: [],
  historyLoading: false,
  run: null,
  runId: null,
  events: [],
  connection: 'idle',
  starting: false,
  error: null,
  tab: 'overview',
  focusSource: null,
  paletteOpen: false,
  theme: 'dark',
  toast: null,
  exporting: false,
  user: null,
  authMode: null,
  registrationOpen: null,
  authBusy: false,
}

function readTheme() {
  try {
    const saved = localStorage.getItem(THEME_KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    /* ignore */
  }
  return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

export function createStore({ client = api, stream = openEventStream, nav = navigate, storage = null } = {}) {
  let state = { ...initialState, theme: readTheme() }
  const listeners = new Set()
  let abort = null
  let streamToken = 0
  let toastTimer = null

  const get = () => state

  function set(patch) {
    const next = typeof patch === 'function' ? patch(state) : patch
    state = { ...state, ...next }
    for (const listener of listeners) listener()
  }

  function subscribe(listener) {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  function toast(message) {
    if (toastTimer) clearTimeout(toastTimer)
    set({ toast: { message, id: Date.now() } })
    toastTimer = setTimeout(() => set({ toast: null }), 3800)
  }

  function applyTheme(theme) {
    set({ theme })
    document.documentElement.dataset.theme = theme
    try {
      storage?.setItem(THEME_KEY, theme)
    } catch {
      /* ignore */
    }
  }

  async function boot() {
    if (state.booted) return
    set({ booted: true })
    document.documentElement.dataset.theme = state.theme
    await Promise.all([loadConfig(), loadMe(), loadHistory()])
  }

  async function loadMe() {
    if (!client.me) return
    try {
      const data = await client.me()
      set({ user: data.user || null, authMode: data.auth_mode || null, registrationOpen: data.registration_open ?? null })
    } catch {
      /* config fetch will surface real errors */
    }
  }

  async function login(email, password) {
    set({ authBusy: true, error: null })
    try {
      const data = await client.login(email, password)
      if (data.token) setSessionToken(data.token)
      set({ user: data.user || null, authMode: data.auth_mode || 'users', registrationOpen: data.registration_open ?? null, authBusy: false })
      loadConfig()
      loadHistory()
      return { ok: true }
    } catch (error) {
      set({ authBusy: false, error: error.message })
      return { ok: false, error: error.message }
    }
  }

  async function register(email, password, displayName) {
    set({ authBusy: true, error: null })
    try {
      const data = await client.register(email, password, displayName)
      if (data.token) setSessionToken(data.token)
      set({ user: data.user || null, authMode: data.auth_mode || 'users', registrationOpen: data.registration_open ?? null, authBusy: false })
      loadConfig()
      loadHistory()
      return { ok: true }
    } catch (error) {
      set({ authBusy: false, error: error.message })
      return { ok: false, error: error.message }
    }
  }

  async function logout() {
    try { await client.logout?.() } catch { /* session may already be gone */ }
    setSessionToken(null)
    stopStream()
    set({ user: null, run: null, runId: null, events: [], history: [], connection: 'idle', tab: 'overview', error: null })
    nav('/')
  }

  async function loadConfig() {
    try {
      const config = await client.config()
      set({ config })
    } catch (error) {
      set({ config: null, error: error.message })
    }
  }

  async function loadHistory() {
    set({ historyLoading: true })
    try {
      const history = await client.listRuns(24)
      set({ history: Array.isArray(history) ? history : [], historyLoading: false })
    } catch {
      set({ historyLoading: false })
    }
  }

  async function start(payload) {
    if (!payload?.question?.trim()) return null
    set({ starting: true, error: null, events: [], run: null, runId: null })
    try {
      const response = await client.createRun({
        question: payload.question.trim(),
        depth: payload.depth,
        mode: payload.mode,
        tiers: payload.tiers,
        report_style: payload.reportStyle || payload.report_style,
        agent_style: payload.agentStyle,
        incognito: payload.incognito || false,
      })
      set({ starting: false, runId: response.run_id, tab: 'overview', focusSource: null })
      nav(`/run/${response.run_id}`)
      await openRun(response.run_id, { force: true })
      return response.run_id
    } catch (error) {
      set({ starting: false, error: error.message })
      toast(error.message)
      return null
    }
  }

  async function openRun(runId, { force = false } = {}) {
    if (!runId) return
    if (!force && state.runId === runId && (abort || state.run?.status === 'complete')) return

    stopStream()
    set({ runId, run: null, events: [], error: null, connection: 'connecting', focusSource: null })

    try {
      const run = await client.getRun(runId)
      set({ run })
      if (isTerminal(run)) {
        const events = await client.events(runId).catch(() => [])
        set({ events: (events || []).slice(-MAX_EVENTS), connection: 'idle' })
        return
      }
      const backlog = await client.events(runId).catch(() => [])
      if (backlog?.length) set({ events: backlog.slice(-MAX_EVENTS) })
      streamFrom(runId)
    } catch (error) {
      set({ connection: 'offline', error: error.status === 404 ? 'Run not found.' : error.message })
    }
  }

  function stopStream() {
    streamToken += 1
    abort?.abort()
    abort = null
  }

  async function streamFrom(runId) {
    const token = ++streamToken
    let attempt = 0

    while (token === streamToken) {
      const lastSeq = state.events.length ? state.events[state.events.length - 1].seq : 0
      const controller = new AbortController()
      abort = controller

      try {
        set({ connection: attempt === 0 ? 'connecting' : 'reconnecting' })
        await stream(runId, {
          after: lastSeq,
          signal: controller.signal,
          onOpen: () => set({ connection: 'live' }),
          onEvent: (event) => {
            if (token !== streamToken) return
            handleEvent(runId, event)
          },
        })
        if (token !== streamToken) return
        if (state.run && isTerminal(state.run)) return
        // Stream ended without a terminal event: reconnect once, then poll.
        attempt += 1
      } catch (error) {
        if (controller.signal.aborted || token !== streamToken) return
        attempt += 1
      }

      if (attempt > 6) {
        set({ connection: 'offline' })
        await pollUntilDone(runId, token)
        return
      }

      await sleep(Math.min(12_000, 600 * 2 ** attempt) + Math.random() * 400)
      if (token !== streamToken) return
      if (state.run?.status && TERMINAL.has(state.run.status)) return
    }
  }

  async function pollUntilDone(runId, token) {
    while (token === streamToken) {
      await sleep(2500)
      if (token !== streamToken) return
      try {
        const run = await client.getRun(runId)
        if (token !== streamToken) return
        set({ run })
        if (isTerminal(run)) {
          const events = await client.events(runId).catch(() => [])
          set({ events: (events || []).slice(-MAX_EVENTS) })
          loadHistory()
          return
        }
      } catch {
        /* keep polling */
      }
    }
  }

  function handleEvent(runId, event) {
    const events = mergeEvent(state.events, event)
    set({ events: events.slice(-MAX_EVENTS) })

    if (event.type === 'run_started') {
      set({
        run: {
          ...(state.run || {}),
          run_id: runId,
          question: state.run?.question || event.data?.question,
          mode: state.run?.mode || event.data?.mode,
          status: 'running',
          progress: state.run?.progress || 0,
        },
      })
    }

    if (event.type === 'error') {
      set({ error: event.message, connection: 'offline' })
    }

    if (event.type === 'stage_completed' && event.data?.progress != null && state.run) {
      set({ run: { ...state.run, progress: event.data.progress, status: 'running' } })
    }

    if (TERMINAL.has(event.type)) {
      refreshRun(runId, event.type)
    }
  }

  async function refreshRun(runId, finalType) {
    try {
      const run = await client.getRun(runId)
      set({ run })
      if (run.result) {
        const events = await client.events(runId).catch(() => null)
        if (events?.length) set({ events: events.slice(-MAX_EVENTS) })
      }
      if (finalType === 'error') set({ error: run.error || 'The run failed.' })
      if (finalType === 'complete') toast('Brief complete.')
    } catch {
      /* leave the last known state */
    } finally {
      set({ connection: 'idle' })
      stopStream()
      loadHistory()
    }
  }

  async function cancel() {
    if (!state.runId) return
    try {
      await client.cancelRun(state.runId)
      toast('Cancelling…')
    } catch (error) {
      toast(error.message)
    }
  }

  async function removeRun(runId) {
    try {
      await client.deleteRun(runId)
      set({ history: state.history.filter((item) => item.run_id !== runId) })
      if (state.runId === runId) {
        stopStream()
        set({ run: null, runId: null, events: [], connection: 'idle', tab: 'overview' })
        nav('/')
      }
    } catch (error) {
      toast(error.message)
    }
  }

  async function exportRun(format) {
    if (!state.runId) return
    if (format === 'print') {
      // Printing only emits what is on screen, so make the report the current view first.
      set({ tab: 'report' })
      window.setTimeout(() => window.print(), 180)
      return
    }
    set({ exporting: true })
    try {
      const name = await downloadExport(state.runId, format)
      toast(`Exported ${name}`)
    } catch (error) {
      toast(error.message)
    } finally {
      set({ exporting: false })
    }
  }

  function focusSource(sourceId) {
    if (!sourceId) {
      set({ focusSource: null })
      return
    }
    set({ tab: 'sources', focusSource: sourceId })
  }

  function filterSource(sourceId) {
    set({ focusSource: sourceId || null })
  }

  function focusEvidence(sourceId) {
    if (!sourceId) {
      set({ focusSource: null })
      return
    }
    set({ tab: 'evidence', focusSource: sourceId })
  }

  const actions = {
    boot,
    loadHistory,
    loadMe,
    login,
    register,
    logout,
    start,
    openRun,
    cancel,
    removeRun,
    exportRun,
    focusSource,
    filterSource,
    focusEvidence,
    notify: toast,
    setTab: (tab) => set({ tab, focusSource: null }),
    setPalette: (paletteOpen) => set({ paletteOpen }),
    toggleTheme: () => applyTheme(state.theme === 'dark' ? 'light' : 'dark'),
    dismissError: () => set({ error: null }),
    clearRun: () => {
      stopStream()
      set({ run: null, runId: null, events: [], error: null, connection: 'idle', tab: 'overview' })
    },
  }

  state = { ...state, actions }

  return { get, subscribe, actions, ...actions }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export const store = createStore({
  storage: typeof window !== 'undefined' ? window.localStorage : null,
})

export function useStore(selector = (s) => s) {
  return useSyncExternalStore(
    store.subscribe,
    () => selector(store.get()),
    () => selector(store.get()),
  )
}

export function useDerived() {
  const run = useStore((s) => s.run)
  const events = useStore((s) => s.events)
  return useMemo(() => aggregate(events, run), [events, run])
}
