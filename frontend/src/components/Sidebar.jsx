import { useState } from 'react'
import { useStore } from '../lib/store.js'
import { Icon } from './ui.jsx'

const NAV = [
  { key: 'landing', label: 'New research', href: '#/', icon: 'spark' },
  { key: 'board', label: 'Runs board', href: '#/board', icon: 'grid' },
  { key: 'history', label: 'History', href: '#/history', icon: 'history' },
  { key: 'settings', label: 'Providers', href: '#/settings', icon: 'gear' },
  { key: 'access', label: 'MCP & CLI', href: '#/access', icon: 'terminal' },
]

function readCollapsed() {
  try { return localStorage.getItem('nexus.sidebar') === 'collapsed' } catch { return false }
}

/**
 * App-level sidebar navigation. Desktop: persistent rail with an
 * icon-only collapsed mode (persisted). Mobile: glass drawer toggled
 * from the topbar hamburger.
 */
export default function Sidebar({ routeName, mobileOpen, onClose }) {
  const user = useStore((s) => s.user)
  const authMode = useStore((s) => s.authMode)
  const theme = useStore((s) => s.theme)
  const logout = useStore((s) => s.actions.logout)
  const toggleTheme = useStore((s) => s.actions.toggleTheme)
  const setPalette = useStore((s) => s.actions.setPalette)
  const config = useStore((s) => s.config)
  const connection = useStore((s) => s.connection)
  const runId = useStore((s) => s.runId)
  const [collapsed, setCollapsed] = useState(readCollapsed)

  function toggleCollapsed() {
    setCollapsed((value) => {
      const next = !value
      try { localStorage.setItem('nexus.sidebar', next ? 'collapsed' : 'open') } catch { /* ignore */ }
      return next
    })
  }

  const activeKey = routeName === 'run' || routeName === 'compare' ? 'board' : routeName

  return (
    <>
      {mobileOpen ? (
        <button type="button" className="sidebar-scrim" aria-label="Close navigation" onClick={onClose} />
      ) : null}
      <aside
        className={`sidebar${collapsed ? ' collapsed' : ''}${mobileOpen ? ' open' : ''}`}
        aria-label="Primary"
      >
        <a className="side-brand" href="#/" onClick={onClose} aria-label="NEXUS home">
          <span className="brand-mark" aria-hidden="true"><span>N</span></span>
          <span className="side-brand-text">
            <span className="brand-name">NEXUS</span>
            <span className="brand-sub">Research Intelligence</span>
          </span>
        </a>

        <nav className="side-nav">
          {NAV.map((item) => (
            <a
              key={item.key}
              href={item.href}
              className={`side-link${activeKey === item.key ? ' active' : ''}`}
              aria-current={activeKey === item.key ? 'page' : undefined}
              onClick={onClose}
              title={item.label}
            >
              <Icon name={item.icon} size={17} />
              <span className="side-link-label">{item.label}</span>
              {activeKey === item.key ? <span className="side-link-dot" aria-hidden="true" /> : null}
            </a>
          ))}
        </nav>

        <div className="side-status" title="Runtime status">
          <span className="conn-dot" style={{ background: config?.llm_available ? 'var(--ok)' : 'var(--warn)' }} />
          <span className="side-link-label">
            {config ? (config.llm_available ? 'Models online' : 'Demo only') : 'Loading…'}
            {runId ? ` · ${connection}` : ''}
          </span>
        </div>

        <button type="button" className="side-link side-foot-btn" onClick={() => setPalette(true)}
                aria-label="Open command palette" title="Command palette (⌘K)">
          <Icon name="search" size={17} />
          <span className="side-link-label">Search</span>
          <span className="side-link-label kbd" style={{ marginLeft: 'auto' }}>⌘K</span>
        </button>

        <div className="side-foot">
          {authMode !== 'users' ? (
            <a className="side-link" href="#/login" onClick={onClose}
               title={authMode === 'shared' ? 'API-key mode — open account page' : 'Local mode — open account page'}>
              <Icon name={authMode === 'shared' ? 'key' : 'user'} size={17} />
              <span className="side-link-label">{authMode === 'shared' ? 'API key' : 'Account'}</span>
            </a>
          ) : user ? (
              <div className="side-user">
                <span className="avatar" aria-hidden="true">
                  {(user.display_name || user.email || '?').slice(0, 1).toUpperCase()}
                </span>
                <span className="side-link-label side-user-name">{user.display_name || user.email}</span>
                <button type="button" className="icon-btn" onClick={logout} aria-label="Log out" title="Log out">
                  <Icon name="logout" size={14} />
                </button>
              </div>
            ) : (
              <a className="side-link" href="#/login" onClick={onClose} title="Log in">
                <Icon name="user" size={17} />
                <span className="side-link-label">Log in</span>
              </a>
            )}

          <button type="button" className="side-link side-foot-btn" onClick={toggleTheme}
                  aria-label="Toggle theme" title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={17} />
            <span className="side-link-label">{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
          </button>

          <button type="button" className="side-link side-foot-btn only-desktop" onClick={toggleCollapsed}
                  aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
            <Icon name="chevron" size={16} className={collapsed ? 'flip' : ''} />
            <span className="side-link-label">Collapse</span>
          </button>
        </div>
      </aside>
    </>
  )
}
