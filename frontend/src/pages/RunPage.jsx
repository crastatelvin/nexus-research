import { useState } from 'react'
import { api } from '../lib/api.js'
import { useStore, useDerived } from '../lib/store.js'
import { navigate } from '../lib/router.js'
import { percent } from '../lib/format.js'
import StageRail from '../components/StageRail.jsx'
import Tabs from '../components/Tabs.jsx'
import Overview from '../components/Overview.jsx'
import Sources from '../components/Sources.jsx'
import Evidence from '../components/Evidence.jsx'
import ReportView from '../components/ReportView.jsx'
import MetricsView from '../components/MetricsView.jsx'
import Activity from '../components/Activity.jsx'
import VerificationCard from '../components/VerificationCard.jsx'
import SwarmPanel from '../components/SwarmPanel.jsx'
import Composer from '../components/Composer.jsx'
import HistoryList from '../components/HistoryList.jsx'
import { Glass, Icon, Spinner } from '../components/ui.jsx'

const ACTIVE = new Set(['queued', 'running', 'cancelling'])

export default function RunPage({ runId }) {
  const run = useStore((s) => s.run)
  const events = useStore((s) => s.events)
  const tab = useStore((s) => s.tab)
  const focusSource = useStore((s) => s.focusSource)
  const actions = useStore((s) => s.actions)
  const { stages, progress, activeStage, swarm } = useDerived()

  const result = run?.result || null
  const status = run?.status || (events.length ? 'running' : 'queued')
  const isActive = ACTIVE.has(status)
  const question =
    run?.question || events.find((event) => event.type === 'run_started')?.data?.question || 'Loading research run…'

  const counts = result ? { evidence: result.findings?.length, sources: result.sources?.length } : {}

  const statusLine = (() => {
    if (status === 'complete') {
      return `${result?.sources?.length || 0} sources · ${percent(result?.verification?.coverage || 0)} grounded · ${result?.critique?.confidence || '—'} confidence`
    }
    if (status === 'error') return run?.error || 'The run failed.'
    if (status === 'cancelled') return 'Cancelled by operator.'
    if (activeStage) return `${activeStage} · ${percent(progress)}`
    return 'Queued…'
  })()

  const [followText, setFollowText] = useState('')
  const [followBusy, setFollowBusy] = useState(false)

  async function submitFollowup(event) {
    event.preventDefault()
    const question = followText.trim()
    if (!question || !runId || followBusy) return
    setFollowBusy(true)
    try {
      const created = await api.followup(runId, question)
      actions.notify('Follow-up launched')
      navigate(`/run/${created.run_id}`)
      actions.openRun(created.run_id, { force: true })
    } catch (err) {
      actions.notify(err.message)
    } finally {
      setFollowBusy(false)
    }
  }

  async function shareRun() {
    try {
      const share = await api.createShare(runId)
      const url = `${window.location.origin}${window.location.pathname}#/shared/${share.token}`.replace('/#/', '/#/')
      const link = share.url.startsWith('#') ? `${window.location.origin}${window.location.pathname}${share.url}` : url
      await navigator.clipboard.writeText(link)
      actions.notify('Share link copied (expires in 7 days)')
    } catch (err) {
      actions.notify(err.message)
    }
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(window.location.href)
      actions.notify('Link copied to clipboard.')
    } catch {
      actions.notify('Copy failed — select the address bar instead.')
    }
  }

  return (
    <div className="workspace">
      <aside className="rail no-print">
        <ComposerCompact />
        <HistoryRail />
      </aside>

      <section className="stage-column" style={{ display: 'flex', flexDirection: 'column', gap: '16px', minWidth: 0 }}>
        <Glass className="run-head" sheen>
          <div className="run-head-top">
            <span className={`badge tone-${status === 'complete' ? 'ok' : status === 'error' ? 'bad' : status === 'cancelled' ? 'medium' : 'info'}`}>
              {status}
            </span>
            <span className="chip-static">{run?.mode || 'demo'} mode</span>
            <span className="chip-static">{run?.options?.depth || 'standard'} depth</span>
            {run?.incognito ? (
              <span className="chip-static" style={{ color: 'var(--accent-2)' }} title="Hidden from history; auto-purged 15 minutes after completion">
                incognito · not saved
              </span>
            ) : null}
            {isActive ? <span className="chip-static">{percent(progress)}</span> : null}
          </div>

          <h1 className="run-question">{question}</h1>

          <div className="run-actions">
            <div className="run-status">
              {isActive ? <Spinner size={14} /> : null}
              <span style={{ fontSize: '12.5px', color: 'var(--ink-dim)' }}>{statusLine}</span>
              <span className="meter" style={{ '--value': `${Math.round(progress * 100)}%` }} aria-hidden="true">
                <span />
              </span>
            </div>

            <div className="run-buttons">
              {isActive ? (
                <button type="button" className="btn danger sm" onClick={actions.cancel}>
                  <Icon name="stop" size={13} /> Cancel
                </button>
              ) : null}

              <button type="button" className="btn ghost sm" onClick={copyLink} title="Copy a shareable link">
                <Icon name="copy" size={13} /> Link
              </button>
              {status === 'complete' ? (
                <button type="button" className="btn ghost sm" onClick={shareRun} title="Create a public read-only share link (7 days)">
                  <Icon name="share" size={13} /> Share
                </button>
              ) : null}
              <button
                type="button"
                className="btn ghost sm"
                onClick={() => {
                  actions.clearRun()
                  navigate('/')
                }}
              >
                <Icon name="spark" size={13} /> New
              </button>
            </div>
          </div>

          {run?.error && status === 'error' ? (
            <div className="error-banner">
              <Icon name="alert" size={15} />
              <span>{run.error}</span>
            </div>
          ) : null}

          {status === 'complete' ? (
            <form className="followup-row" onSubmit={submitFollowup}>
              <input
                value={followText}
                onChange={(e) => setFollowText(e.target.value)}
                placeholder="Ask a follow-up — starts a linked run…"
                aria-label="Follow-up question"
              />
              <button type="submit" className="btn sm" disabled={followBusy || !followText.trim()}>
                <Icon name="arrow" size={13} /> Follow up
              </button>
            </form>
          ) : null}
        </Glass>

        <StageRail stages={stages} />

        <Tabs active={tab} onChange={actions.setTab} counts={counts} />

        <div id="tab-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="tab-panel">
          {result ? (
            <>
              {tab === 'overview' ? <Overview result={result} /> : null}
              {tab === 'evidence' ? <Evidence findings={result.findings || []} sources={result.sources || []} /> : null}
              {tab === 'sources' ? <Sources sources={result.sources || []} focusSource={focusSource} /> : null}
              {tab === 'report' ? <ReportView result={result} /> : null}
              {tab === 'metrics' ? <MetricsView result={result} /> : null}
            </>
          ) : status === 'error' ? (
            <Glass className="empty" style={{ padding: '56px 24px' }}>
              <span className="glyph"><Icon name="alert" size={26} /></span>
              <span>{run?.error || 'The run ended before a brief was produced.'}</span>
              <a className="btn sm" href="#/" style={{ marginTop: '8px' }}>Start a new run</a>
            </Glass>
          ) : (
            <Pending tab={tab} activeStage={activeStage} progress={progress} />
          )}
        </div>
      </section>

      <aside className="side no-print">
        <VerificationCard
          result={result}
          progress={progress}
          events={events}
          warnings={result?.warnings}
        />
        <SwarmPanel swarm={swarm} active={isActive} depth={run?.options?.depth} agentStyle={run?.options?.agent_style} />
        <Activity events={events} />
      </aside>
    </div>
  )
}

function Pending({ tab, activeStage, progress }) {
  return (
    <Glass className="empty" style={{ padding: '56px 24px', alignItems: 'stretch', textAlign: 'left' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px', justifyContent: 'center' }}>
        <Spinner size={18} />
        <span style={{ color: 'var(--ink-dim)' }}>
          {activeStage ? `${activeStage} is working · ${percent(progress)}` : 'Waiting for the crew…'}
        </span>
      </div>
      <div className="skeleton" style={{ height: 16, width: '72%', margin: '26px auto 0' }} />
      <div className="skeleton" style={{ height: 16, width: '90%', margin: '12px auto 0' }} />
      <div className="skeleton" style={{ height: 16, width: '84%', margin: '12px auto 0' }} />
      <div className="skeleton" style={{ height: 120, width: '100%', margin: '22px auto 0' }} />
      <div style={{ textAlign: 'center', marginTop: '18px', color: 'var(--ink-faint)', fontSize: '12px' }}>
        {tab === 'report'
          ? 'The brief is written after verification and critique.'
          : 'Results appear here the moment the run completes.'}
      </div>
    </Glass>
  )
}

function ComposerCompact() {
  return <Composer compact />
}

function HistoryRail() {
  return <HistoryList />
}
