import { useEffect, useMemo, useRef, useState } from 'react'
import { useStore } from '../lib/store.js'
import { navigate } from '../lib/router.js'
import { Icon } from './ui.jsx'

const BASE_COMMANDS = [
  { id: 'new', label: 'New research', hint: 'Clear the stage', icon: 'spark', kind: 'action' },
  { id: 'board', label: 'Runs board', hint: 'Live workstreams', icon: 'grid', kind: 'nav' },
  { id: 'history', label: 'Run history', hint: 'All runs', icon: 'history', kind: 'nav' },
  { id: 'settings', label: 'Providers & settings', hint: 'Test endpoints', icon: 'gear', kind: 'nav' },
  { id: 'access', label: 'MCP & CLI access', hint: 'Agent integrations', icon: 'terminal', kind: 'nav' },
  { id: 'theme', label: 'Toggle appearance', hint: 'Dark / light', icon: 'sun', kind: 'action' },
]

const TAB_COMMANDS = [
  { id: 'overview', label: 'Go to Overview', hint: 'Summary', icon: 'spark' },
  { id: 'evidence', label: 'Go to Evidence', hint: 'Quotes & verdicts', icon: 'layers' },
  { id: 'sources', label: 'Go to Sources', hint: 'Retrieved pages', icon: 'book' },
  { id: 'report', label: 'Go to Report', hint: 'Final brief', icon: 'file' },
  { id: 'metrics', label: 'Go to Metrics', hint: 'Run telemetry', icon: 'layers2' },
]

export default function CommandPalette() {
  const open = useStore((s) => s.paletteOpen)
  const runId = useStore((s) => s.runId)
  const run = useStore((s) => s.run)
  const history = useStore((s) => s.history)
  const actions = useStore((s) => s.actions)

  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(0)
  const inputRef = useRef(null)

  const commands = useMemo(() => {
    const list = BASE_COMMANDS.map((command) => {
      if (command.id === 'new') return { ...command, run: () => { actions.clearRun(); navigate('/') } }
      if (command.id === 'board') return { ...command, run: () => navigate('/board') }
      if (command.id === 'history') return { ...command, run: () => { navigate('/history'); actions.loadHistory() } }
      if (command.id === 'settings') return { ...command, run: () => navigate('/settings') }
      if (command.id === 'access') return { ...command, run: () => navigate('/access') }
      if (command.id === 'theme') return { ...command, run: () => actions.toggleTheme() }
      return command
    })
    if (runId) {
      list.push(
        ...TAB_COMMANDS.map((command) => ({
          ...command,
          run: () => actions.setTab(command.id),
        })),
      )
      if (run && !['complete', 'error', 'cancelled'].includes(run.status)) {
        list.push({ id: 'cancel', label: 'Cancel this run', hint: 'Stop the crew', icon: 'stop', tone: 'bad', run: actions.cancel })
      }
      list.push(
        { id: 'md', label: 'Export Markdown', hint: '.md', icon: 'download', run: () => actions.exportRun('md') },
        { id: 'json', label: 'Export JSON', hint: '.json', icon: 'copy', run: () => actions.exportRun('json') },
        { id: 'bib', label: 'Export BibTeX', hint: '.bib', icon: 'book', run: () => actions.exportRun('bibtex') },
        { id: 'print', label: 'Print / save PDF', hint: 'Browser print', icon: 'file', run: () => actions.exportRun('print') },
      )
    }
    for (const item of history.slice(0, 5)) {
      list.push({
        id: `open-${item.run_id}`,
        label: item.question,
        hint: `Open · ${item.depth}`,
        icon: 'history',
        run: () => {
          navigate(`/run/${item.run_id}`)
          actions.openRun(item.run_id)
        },
      })
    }
    return list
  }, [actions, history, run, runId])

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase()
    if (!term) return commands
    const words = term.split(/\s+/)
    return commands.filter((command) => {
      const haystack = `${command.label} ${command.hint || ''}`.toLowerCase()
      return words.every((word) => haystack.includes(word))
    })
  }, [commands, query])

  useEffect(() => {
    if (open) {
      setQuery('')
      setSelected(0)
      setTimeout(() => inputRef.current?.focus(), 20)
    }
  }, [open])

  useEffect(() => {
    setSelected(0)
  }, [query])

  if (!open) return null

  function activate(command) {
    actions.setPalette(false)
    command.run?.()
  }

  function onKeyDown(event) {
    if (event.key === 'Escape') {
      actions.setPalette(false)
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setSelected((index) => (index + 1) % Math.max(1, filtered.length))
      return
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setSelected((index) => (index - 1 + filtered.length) % Math.max(1, filtered.length))
      return
    }
    if (event.key === 'Enter' && filtered[selected]) {
      event.preventDefault()
      activate(filtered[selected])
    }
  }

  return (
    <div
      className="palette-overlay"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) actions.setPalette(false)
      }}
    >
      <div className="palette glass glass-strong" role="dialog" aria-modal="true" aria-label="Command palette" onKeyDown={onKeyDown}>
        <div className="palette-search">
          <Icon name="search" size={18} />
          <input
            ref={inputRef}
            className="palette-input"
            placeholder="Search actions, tabs and runs…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Command"
            spellCheck={false}
          />
          <span className="kbd">esc</span>
        </div>

        <div className="palette-list">
          {filtered.length === 0 ? (
            <div className="palette-empty">No matching command.</div>
          ) : (
            filtered.map((command, index) => (
              <button
                key={command.id}
                type="button"
                className="palette-item"
                data-selected={index === selected}
                onMouseEnter={() => setSelected(index)}
                onClick={() => activate(command)}
                style={command.tone === 'bad' ? { color: 'var(--bad)' } : undefined}
              >
                <span className="ico">
                  <Icon name={command.icon} size={13} />
                </span>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {command.label}
                </span>
                {command.hint ? <span className="hint">{command.hint}</span> : null}
              </button>
            ))
          )}
        </div>

        <div className="palette-foot">
          <span><span className="kbd">↑</span> <span className="kbd">↓</span> navigate</span>
          <span><span className="kbd">↵</span> run</span>
          <span><span className="kbd">esc</span> close</span>
        </div>
      </div>
    </div>
  )
}
