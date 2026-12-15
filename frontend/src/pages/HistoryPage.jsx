import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { useStore } from '../lib/store.js'
import { formatRelative } from '../lib/format.js'
import { navigate } from '../lib/router.js'
import { Glass, Icon } from '../components/ui.jsx'

export default function HistoryPage() {
  const history = useStore((s) => s.history)
  const loading = useStore((s) => s.historyLoading)
  const runId = useStore((s) => s.runId)
  const openRun = useStore((s) => s.actions.openRun)
  const removeRun = useStore((s) => s.actions.removeRun)
  const loadHistory = useStore((s) => s.actions.loadHistory)
  const notify = useStore((s) => s.actions.notify)
  const [projects, setProjects] = useState([])
  const [projectFilter, setProjectFilter] = useState('all')
  const [compareIds, setCompareIds] = useState([])
  const fileRef = useRef(null)

  useEffect(() => {
    api.projects().then((d) => setProjects(d.projects || [])).catch(() => {})
  }, [history.length])

  const visible = projectFilter === 'all' ? history : history.filter((h) => h.project === projectFilter)

  function toggleCompare(id) {
    setCompareIds((current) => {
      if (current.includes(id)) return current.filter((x) => x !== id)
      return [...current.slice(-1), id]
    })
  }

  async function assignProject(runId, project) {
    try {
      await api.setProject(runId, project || null)
      notify(project ? `Moved to “${project}”` : 'Removed from project')
      loadHistory()
    } catch (err) { notify(err.message) }
  }

  async function importFile(event) {
    const file = event.target.files?.[0]
    if (!file) return
    try {
      const bundle = JSON.parse(await file.text())
      const created = await api.importBundle(bundle)
      notify('Bundle imported')
      loadHistory()
      navigate(`/run/${created.run_id}`)
    } catch (err) {
      notify(`Import failed: ${err.message}`)
    }
    event.target.value = ''
  }

  return (
    <section style={{ paddingTop: '28px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: '12px' }}>
        <h1 style={{ fontSize: 'clamp(28px, 4vw, 44px)', letterSpacing: '-0.035em', fontWeight: 660 }}>Runs</h1>
        <span className="chip-static">{history.length}</span>
        <span style={{ flex: 1 }} />
        <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={importFile} aria-label="Import bundle" />
        <button type="button" className="btn ghost sm" onClick={() => fileRef.current?.click()}>
          <Icon name="download" size={13} /> Import bundle
        </button>
        {compareIds.length === 2 ? (
          <a className="btn sm" href={`#/compare/${compareIds[0]}/${compareIds[1]}`}>
            <Icon name="layers" size={13} /> Compare selected
          </a>
        ) : null}
        <a className="btn sm" href="#/">
          <Icon name="spark" size={13} /> New research
        </a>
      </div>

      {projects.length ? (
        <div className="filter-row" role="group" aria-label="Filter by project">
          <button type="button" className={`chip${projectFilter === 'all' ? ' active' : ''}`} onClick={() => setProjectFilter('all')}>
            All projects
          </button>
          {projects.map((name) => (
            <button key={name} type="button" className={`chip${projectFilter === name ? ' active' : ''}`} onClick={() => setProjectFilter(name)}>
              {name}
            </button>
          ))}
        </div>
      ) : null}

      {loading && !history.length ? (
        <Glass className="empty">Loading runs…</Glass>
      ) : history.length === 0 ? (
        <Glass className="empty" style={{ padding: '64px 24px' }}>
          <span className="glyph"><Icon name="search" size={26} /></span>
          <span>No runs yet.</span>
          <a className="btn primary sm" href="#/" style={{ marginTop: '10px' }}>Ask your first question</a>
        </Glass>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {visible.map((item) => (
            <Glass
              key={item.run_id}
              as="div"
              className="panel"
              style={{ display: 'flex', alignItems: 'center', gap: '14px', flexWrap: 'wrap' }}
            >
              <span className={`status-dot ${item.status}`} style={{ width: 8, height: 8 }} />
              <button
                type="button"
                onClick={() => {
                  navigate(`/run/${item.run_id}`)
                  openRun(item.run_id)
                }}
                style={{ flex: 1, minWidth: '220px', textAlign: 'left' }}
              >
                <span style={{ fontSize: '14.5px', lineHeight: 1.4, display: 'block' }}>{item.question}</span>
                <span className="history-meta" style={{ marginTop: '6px' }}>
                  <span>{item.mode}</span>
                  <span>·</span>
                  <span>{item.depth}</span>
                  <span>·</span>
                  <span>{formatRelative(item.created_at)}</span>
                  {item.source_count ? (<><span>·</span><span>{item.source_count} sources</span></>) : null}
                  {item.error ? (<><span>·</span><span style={{ color: 'var(--bad)' }}>{item.error.slice(0, 80)}</span></>) : null}
                </span>
              </button>

              {item.confidence ? <span className="badge tone-medium">{item.confidence}</span> : null}
              {item.run_id === runId ? <span className="chip-static">open</span> : null}

              <label className="chip-static" style={{ cursor: 'pointer' }} title="Select for compare">
                <input type="checkbox" checked={compareIds.includes(item.run_id)}
                       onChange={() => toggleCompare(item.run_id)} aria-label="Select for compare" />
                compare
              </label>
              <select
                className="mode-select"
                style={{ height: 30, fontSize: 12 }}
                value={item.project || ''}
                onChange={(e) => assignProject(item.run_id, e.target.value)}
                aria-label="Project"
                title="Project"
              >
                <option value="">No project</option>
                {[...new Set([...projects, item.project].filter(Boolean))].map((name) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>

              <button
                type="button"
                className="icon-btn"
                title="Delete run"
                onClick={() => removeRun(item.run_id)}
                style={{ width: 32, height: 32 }}
              >
                <Icon name="x" size={13} />
              </button>
            </Glass>
          ))}
        </div>
      )}
    </section>
  )
}
