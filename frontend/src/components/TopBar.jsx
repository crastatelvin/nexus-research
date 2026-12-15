import { useStore } from '../lib/store.js'
import { Icon } from './ui.jsx'

const CONNECTION_LABEL = {
  idle: 'Ready',
  connecting: 'Connecting',
  live: 'Live',
  reconnecting: 'Reconnecting',
  offline: 'Offline',
}

export default function TopBar({ onMenu }) {
  const connection = useStore((s) => s.connection)
  const runId = useStore((s) => s.runId)
  const theme = useStore((s) => s.theme)
  const config = useStore((s) => s.config)
  const user = useStore((s) => s.user)
  const authMode = useStore((s) => s.authMode)
  const logout = useStore((s) => s.actions.logout)
  const setPalette = useStore((s) => s.actions.setPalette)
  const toggleTheme = useStore((s) => s.actions.toggleTheme)

  const modeLabel = config ? (config.llm_available ? 'Models online' : 'Demo only') : 'Loading…'

  return (
    <header className="topbar">
      <a className="brand" href="#/" aria-label="NEXUS home">
        <span className="brand-mark" aria-hidden="true">
          <span>N</span>
        </span>
        <span className="brand-text">
          <span className="brand-name">NEXUS</span>
          <span className="brand-sub">Research Intelligence</span>
        </span>
      </a>

      {onMenu ? (
        <button type="button" className="icon-btn only-mobile" onClick={onMenu} aria-label="Open navigation">
          <Icon name="menu" />
        </button>
      ) : null}

      <span className="topbar-spacer" />

      <div className="top-actions">
        {runId ? (
          <span className="conn" data-state={connection} title="Event stream status">
            <span className="conn-dot" />
            <span className="label">{CONNECTION_LABEL[connection] || connection}</span>
          </span>
        ) : null}

        <span className="conn mode-chip" title="Runtime mode">
          <span className="conn-dot" style={{ background: config?.llm_available ? 'var(--ok)' : 'var(--warn)' }} />
          <span className="label">{modeLabel}</span>
        </span>

        <button
          type="button"
          className="icon-btn"
          onClick={() => setPalette(true)}
          aria-label="Open command palette"
          title="Command palette (⌘K)"
        >
          <Icon name="search" />
        </button>

        <a className="icon-btn" href="#/history" aria-label="Run history" title="History">
          <Icon name="history" />
        </a>

        <a className="icon-btn" href="#/board" aria-label="Runs board" title="Runs board">
          <Icon name="grid" />
        </a>

        <a className="icon-btn" href="#/settings" aria-label="Settings" title="Provider settings">
          <Icon name="gear" />
        </a>

        {authMode === 'users' ? (
          user ? (
            <span className="user-chip" title={`${user.email} · ${user.role}`}>
              <span className="avatar" aria-hidden="true">{(user.display_name || user.email || '?').slice(0, 1).toUpperCase()}</span>
              <span className="who">{user.display_name || user.email}</span>
              <button type="button" className="icon-btn" onClick={logout} aria-label="Log out" title="Log out">
                <Icon name="logout" size={13} />
              </button>
            </span>
          ) : (
            <a className="btn sm" href="#/login"><Icon name="user" size={13} /> Log in</a>
          )
        ) : null}

        <button
          type="button"
          className="icon-btn"
          onClick={toggleTheme}
          aria-label="Toggle theme"
          title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
        >
          <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
        </button>
      </div>
    </header>
  )
}
