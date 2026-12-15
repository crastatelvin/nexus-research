import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { useStore } from '../lib/store.js'
import { formatRelative, percent } from '../lib/format.js'
import { navigate } from '../lib/router.js'
import { Badge, Glass, Icon, Spinner } from '../components/ui.jsx'

const ACTIVE = new Set(['queued', 'running'])

/**
 * Live board of every run: queued/running workstreams with progress,
 * one-click cancel, and a batch composer that launches several
 * researches at once (the backend queue fans them out safely).
 */
export default function BoardPage() {
  const notify = useStore((s) => s.actions.notify)
  const openRun = useStore((s) => s.actions.openRun)
  const [runs, setRuns] = useState([])
  const [loading, setLoading] = useState(true)
  const [batchText, setBatchText] = useState('')
  const [depth, setDepth] = useState('quick')
  const [submitting, setSubmitting] = useState(false)
  const timer = useRef(null)

  async function refresh() {
    try {
      const data = await api.listRuns(50)
      setRuns(Array.isArray(data) ? data : [])
    } catch {
      /* keep last board state */
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
    timer.current = setInterval(refresh, 2500)
    return () => clearInterval(timer.current)
  }, [])

  async function launchBatch(event) {
    event.preventDefault()
    const questions = batchText.split('\n').map((q) => q.trim()).filter((q) => q.length >= 3).slice(0, 10)
    if (!questions.length) return
    setSubmitting(true)
    try {
      const created = await api.createBatch({ questions, depth, mode: 'auto' })
      notify(`${created.length} research${created.length === 1 ? '' : 'es'} launched`)
      setBatchText('')
      await refresh()
    } catch (err) {
      notify(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  async function cancel(id) {
    try {
      await api.cancelRun(id)
      notify('Cancelling…')
      refresh()
    } catch (err) {
      notify(err.message)
    }
  }

  const active = runs.filter((r) => ACTIVE.has(r.status))
  const done = runs.filter((r) => !ACTIVE.has(r.status))

  return (
    <section className="board-wrap">
      <div className="settings-head">
        <div>
          <div className="kicker">Mission control</div>
          <h1 className="settings-title">Runs board</h1>
          <p className="settings-sub">
            {active.length} active · {done.length} finished. Launch several researches at once —
            the queue runs up to the server limit and holds the rest in line.
          </p>
        </div>
      </div>

      <Glass as="form" className="batch-composer" sheen onSubmit={launchBatch}>
        <label htmlFor="batch-questions" className="panel-title">Batch launch — one question per line</label>
        <textarea
          id="batch-questions"
          rows={3}
          value={batchText}
          onChange={(e) => setBatchText(e.target.value)}
          placeholder={'Does X cause Y?\nPrivate onion sources on Z?\nLatest arXiv evidence on W?'}
        />
        <div className="batch-row">
          <div className="segmented" role="group" aria-label="Batch depth">
            {['quick', 'standard', 'deep'].map((d) => (
              <button key={d} type="button" className={depth === d ? 'active' : ''} onClick={() => setDepth(d)}>
                {d[0].toUpperCase() + d.slice(1)}
              </button>
            ))}
          </div>
          <button type="submit" className="btn primary sm" disabled={submitting || !batchText.trim()}>
            {submitting ? <Spinner size={13} /> : <Icon name="play" size={13} />}
            Launch batch
          </button>
        </div>
      </Glass>

      {loading && !runs.length ? (
        <div className="provider-grid" aria-busy="true">{[0, 1].map((i) => <div key={i} className="skeleton" style={{ height: 130 }} />)}</div>
      ) : runs.length === 0 ? (
        <Glass className="empty" style={{ padding: '56px 24px' }}>
          <span className="glyph"><Icon name="grid" size={26} /></span>
          <span>No runs yet. Launch a batch above or ask a single question on the home page.</span>
        </Glass>
      ) : (
        <div className="board-grid">
          {runs.map((run, index) => {
            const isActive = ACTIVE.has(run.status)
            return (
              <Glass
                key={run.run_id}
                as="article"
                className="board-card"
                sheen
                style={{ animationDelay: `${Math.min(index, 8) * 60}ms` }}
              >
                <div className="board-top">
                  <span className={`status-dot ${run.status}`} />
                  <Badge tone={run.status === 'complete' ? 'ok' : run.status === 'error' ? 'bad' : run.status === 'cancelled' ? 'medium' : 'info'} plain>
                    {run.status}
                  </Badge>
                  {run.project ? <span className="chip-static">{run.project}</span> : null}
                  <span className="board-age">{formatRelative(run.created_at)}</span>
                </div>
                <button
                  type="button"
                  className="board-q"
                  onClick={() => { navigate(`/run/${run.run_id}`); openRun(run.run_id, { force: true }) }}
                >
                  {run.question}
                </button>
                <div className="board-meta">
                  <span>{run.depth}</span><span>·</span><span>{run.mode}</span>
                  {run.source_count ? (<><span>·</span><span>{run.source_count} sources</span></>) : null}
                  {run.confidence ? <Badge tone="muted" plain style={{ marginLeft: 'auto' }}>{run.confidence}</Badge> : null}
                </div>
                {isActive ? (
                  <div className="board-progress">
                    <div className="meter" style={{ '--value': `${Math.round((run.progress || 0) * 100)}%` }} aria-hidden="true"><span /></div>
                    <span>{run.status === 'queued' ? 'in queue' : percent(run.progress || 0)}</span>
                    <button type="button" className="btn danger sm" onClick={() => cancel(run.run_id)}>
                      <Icon name="stop" size={12} /> Cancel
                    </button>
                  </div>
                ) : null}
                {run.error && run.status === 'error' ? <div className="board-error">{run.error.slice(0, 120)}</div> : null}
              </Glass>
            )
          })}
        </div>
      )}
    </section>
  )
}
