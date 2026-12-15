const TABS = [
  { key: 'overview', label: 'Overview' },
  { key: 'evidence', label: 'Evidence' },
  { key: 'sources', label: 'Sources' },
  { key: 'report', label: 'Report' },
  { key: 'metrics', label: 'Metrics' },
]

export default function Tabs({ active, onChange, counts = {} }) {
  function onKeyDown(event) {
    const index = TABS.findIndex((tab) => tab.key === active)
    if (event.key === 'ArrowRight') {
      event.preventDefault()
      onChange(TABS[(index + 1) % TABS.length].key)
    }
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      onChange(TABS[(index - 1 + TABS.length) % TABS.length].key)
    }
  }

  return (
    <div className="tabs glass no-print" role="tablist" aria-label="Run views" onKeyDown={onKeyDown}>
      {TABS.map((tab) => (
        <button
          key={tab.key}
          type="button"
          role="tab"
          id={`tab-${tab.key}`}
          aria-selected={active === tab.key}
          aria-controls="tab-panel"
          tabIndex={active === tab.key ? 0 : -1}
          className={`tab${active === tab.key ? ' active' : ''}`}
          onClick={() => onChange(tab.key)}
        >
          {tab.label}
          {counts[tab.key] != null ? <span className="count">{counts[tab.key]}</span> : null}
        </button>
      ))}
    </div>
  )
}
