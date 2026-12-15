import { useEffect, useRef, useState } from 'react'
import { useStore } from '../lib/store.js'
import { Glass, Icon, Spinner } from './ui.jsx'

const TIERS = [
  { key: 'surface', label: 'Surface', hint: 'Clearnet web, news, reference' },
  { key: 'academic', label: 'Academic', hint: 'arXiv, journals, preprints' },
  { key: 'code', label: 'Code', hint: 'Repositories, implementations' },
  { key: 'community', label: 'Community', hint: 'Forums, practitioner signal' },
  { key: 'onion', label: 'Onion', hint: 'Tor-indexed sources (requires proxy)' },
]

const DEPTHS = [
  { key: 'quick', label: 'Quick', hint: '4 sources · 3 queries' },
  { key: 'standard', label: 'Standard', hint: '8 sources · 6 queries' },
  { key: 'deep', label: 'Deep', hint: '14 sources · 9 queries' },
  { key: 'exhaustive', label: 'Exhaustive', hint: '24 sources · 12 queries' },
]

export default function Composer({ compact = false }) {
  const config = useStore((s) => s.config)
  const starting = useStore((s) => s.starting)
  const error = useStore((s) => s.error)
  const start = useStore((s) => s.actions.start)
  const dismissError = useStore((s) => s.actions.dismissError)

  const [question, setQuestion] = useState('')
  const [depth, setDepth] = useState('standard')
  const [mode, setMode] = useState('auto')
  const [incognito, setIncognito] = useState(false)
  const [agentStyle, setAgentStyle] = useState(() => {
    try { return localStorage.getItem('nexus.agent_style') || 'swarm' } catch { return 'swarm' }
  })
  const [reportStyle, setReportStyle] = useState(() => {
    try { return localStorage.getItem('nexus.report_style') || 'analytical' } catch { return 'analytical' }
  })
  const [tiers, setTiers] = useState(() => new Set(['surface', 'academic', 'code', 'community']))
  const [focused, setFocused] = useState(false)
  const textarea = useRef(null)

  const depths = config?.depths?.length ? config.depths : DEPTHS.map((d) => d.key)
  const llmAvailable = config?.llm_available ?? false

  useEffect(() => {
    if (config?.default_depth && depths.includes(config.default_depth)) setDepth(config.default_depth)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config?.default_depth])

  useEffect(() => {
    if (!compact && textarea.current) textarea.current.focus({ preventScroll: true })
  }, [compact])

  function toggleTier(key) {
    setTiers((current) => {
      const next = new Set(current)
      if (next.has(key)) {
        if (next.size === 1) return current
        next.delete(key)
      } else {
        next.add(key)
      }
      return next
    })
  }

  async function submit(event) {
    event?.preventDefault()
    if (!question.trim() || starting) return
    try { localStorage.setItem('nexus.report_style', reportStyle) } catch { /* ignore */ }
    try { localStorage.setItem('nexus.agent_style', agentStyle) } catch { /* ignore */ }
    const id = await start({ question, depth, mode, tiers: [...tiers], reportStyle, incognito, agentStyle })
    if (id) setQuestion('')
  }

  function onKeyDown(event) {
    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault()
      submit()
    }
  }

  return (
    <Glass as="form" className={`composer${compact ? ' compact' : ''}`} sheen onSubmit={submit}>
      <label className="sr-only" htmlFor={compact ? 'q-rail' : 'q-hero'}>
        Research question
      </label>
      <textarea
        id={compact ? 'q-rail' : 'q-hero'}
        ref={textarea}
        className="composer-input"
        rows={compact ? 3 : 2}
        placeholder={
          compact ? 'Ask another question…' : 'What should NEXUS investigate? e.g. Does intermittent fasting improve metabolic health?'
        }
        value={question}
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={onKeyDown}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        disabled={starting}
      />

      <div className="composer-controls">
        <div className="composer-options">
          <div className="segmented" role="group" aria-label="Research depth">
            {depths.map((key) => (
              <button
                key={key}
                type="button"
                className={depth === key ? 'active' : ''}
                onClick={() => setDepth(key)}
                title={DEPTHS.find((d) => d.key === key)?.hint || key}
              >
                {compact
                  ? { quick: 'Quick', standard: 'Std', deep: 'Deep', exhaustive: 'Max' }[key] || key
                  : DEPTHS.find((d) => d.key === key)?.label || key}
              </button>
            ))}
          </div>

          {!compact ? (
            <div className="tier-picker" role="group" aria-label="Evidence tiers">
              {TIERS.map((tier) => (
                <button
                  key={tier.key}
                  type="button"
                  className={`chip${tiers.has(tier.key) ? ' active' : ' off'}`}
                  onClick={() => toggleTier(tier.key)}
                  title={tier.hint}
                  aria-pressed={tiers.has(tier.key)}
                >
                  {tier.label}
                </button>
              ))}
            </div>
          ) : null}
        </div>

        <div className="composer-actions">
          <div className="segmented agent-seg" role="group" aria-label="Agent style" title="Swarm: parallel ReAct researchers that search, fetch and hand off. Pipeline: fixed five-stage flow.">
            <button type="button" className={agentStyle === 'swarm' ? 'active' : ''} onClick={() => setAgentStyle('swarm')}>
              <Icon name="bot" size={12} /> Swarm
            </button>
            <button type="button" className={agentStyle === 'pipeline' ? 'active' : ''} onClick={() => setAgentStyle('pipeline')}>
              <Icon name="list" size={12} /> Pipeline
            </button>
          </div>

          <select
            className="mode-select"
            value={reportStyle}
            onChange={(event) => setReportStyle(event.target.value)}
            aria-label="Report style"
            title="Writing style: analytical, investigative (journalist), RTI-ready, or public-interest briefing"
          >
            <option value="analytical">Analytical</option>
            <option value="investigative">Investigative</option>
            <option value="rti">RTI-ready</option>
            <option value="briefing">Briefing</option>
          </select>

          <button
            type="button"
            className={`chip${incognito ? ' active' : ' off'}`}
            onClick={() => setIncognito((v) => !v)}
            aria-pressed={incognito}
            title="Incognito: not saved to history, auto-purged 15 minutes after completion, queries bypass the search cache"
          >
            <Icon name="eyeoff" size={12} /> Incognito
          </button>

          <select
            className="mode-select"
            value={mode}
            onChange={(event) => setMode(event.target.value)}
            aria-label="Execution mode"
            title="auto uses live models when reachable, otherwise synthetic demo evidence"
          >
            <option value="auto">Auto</option>
            <option value="live" disabled={!llmAvailable}>
              Live{llmAvailable ? '' : ' (no provider)'}
            </option>
            <option value="demo">Demo</option>
          </select>

          <button type="submit" className="btn primary" disabled={!question.trim() || starting}>
            {starting ? <Spinner size={15} /> : <Icon name="play" size={15} />}
            {starting ? 'Starting…' : 'Run research'}
          </button>
        </div>
      </div>

      {!compact ? (
        <div className="composer-hint">
          <span>
            <span className="kbd">⌘</span> <span className="kbd">↵</span> to launch
          </span>
          <span>
            <span className="kbd">⌘</span> <span className="kbd">K</span> for commands
          </span>
          {focused ? <span>Quotes are verified against source text before they reach the brief.</span> : null}
        </div>
      ) : null}

      {error ? (
        <div className="error-banner" role="alert" style={{ marginTop: '12px' }}>
          <Icon name="alert" size={15} />
          <span style={{ flex: 1 }}>{error}</span>
          <button type="button" className="icon-btn" onClick={dismissError} aria-label="Dismiss error">
            <Icon name="x" size={14} />
          </button>
        </div>
      ) : null}
    </Glass>
  )
}
