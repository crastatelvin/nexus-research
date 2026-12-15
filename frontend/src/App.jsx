import { useEffect, useState } from 'react'
import { useStore } from './lib/store.js'
import { useRoute } from './lib/router.js'
import Ambient from './components/Ambient.jsx'
import TopBar from './components/TopBar.jsx'
import Sidebar from './components/Sidebar.jsx'
import CommandPalette from './components/CommandPalette.jsx'
import LandingPage from './pages/LandingPage.jsx'
import RunPage from './pages/RunPage.jsx'
import HistoryPage from './pages/HistoryPage.jsx'
import SettingsPage from './pages/SettingsPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import BoardPage from './pages/BoardPage.jsx'
import ComparePage from './pages/ComparePage.jsx'
import SharedPage from './pages/SharedPage.jsx'
import AccessPage from './pages/AccessPage.jsx'

export default function App() {
  const route = useRoute()
  const user = useStore((s) => s.user)
  const authMode = useStore((s) => s.authMode)
  const booted = useStore((s) => s.booted)
  const actions = useStore((s) => s.actions)
  const paletteOpen = useStore((s) => s.paletteOpen)
  const [navOpen, setNavOpen] = useState(false)
  const toast = useStore((s) => s.toast)

  useEffect(() => {
    actions.boot()
  }, [actions])

  useEffect(() => {
    if (route.name === 'run' && route.id) actions.openRun(route.id)
    if (route.name === 'history') actions.loadHistory()
    window.scrollTo(0, 0)
  }, [actions, route.name, route.id])

  useEffect(() => {
    function onKeyDown(event) {
      const meta = event.metaKey || event.ctrlKey
      if (meta && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        actions.setPalette(!paletteOpen)
        return
      }
      if (event.key === 'Escape' && paletteOpen) {
        actions.setPalette(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [actions, paletteOpen])

  return (
    <div className="app-shell">
      <Ambient />
      <Sidebar routeName={route.name} mobileOpen={navOpen} onClose={() => setNavOpen(false)} />
      <div className="shell-main">
      <TopBar onMenu={() => setNavOpen((v) => !v)} />

      <main className="app-main" key={route.name}>
        {booted && authMode === 'users' && !user && route.name !== 'login' && route.name !== 'shared' ? (
          <LoginPage />
        ) : route.name === 'login' && authMode === 'users' && !user ? (
          <LoginPage />
        ) : route.name === 'landing' ? <LandingPage /> : null}
        {route.name === 'run' ? <RunPage key={route.id} runId={route.id} /> : null}
        {route.name === 'history' ? <HistoryPage /> : null}
        {route.name === 'settings' ? <SettingsPage /> : null}
        {route.name === 'board' ? <BoardPage /> : null}
        {route.name === 'compare' ? <ComparePage key={`${route.id}-${route.other}`} id={route.id} other={route.other} /> : null}
        {route.name === 'shared' ? <SharedPage key={route.id} token={route.id} /> : null}
        {route.name === 'access' ? <AccessPage /> : null}
      </main>
      </div>

      <CommandPalette />

      {toast ? (
        <div className="toast-host" aria-live="polite">
          <div className="toast glass glass-strong" key={toast.id}>{toast.message}</div>
        </div>
      ) : null}
    </div>
  )
}
