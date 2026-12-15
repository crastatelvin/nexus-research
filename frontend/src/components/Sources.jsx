import { useEffect, useState } from 'react'
import { useStore } from '../lib/store.js'
import { formatNumber, hostOf, sourceQuality, titleCase } from '../lib/format.js'
import { Badge, Glass, Icon } from './ui.jsx'

const TIER_TONE = {
  academic: 'high',
  code: 'info',
  surface: 'muted',
  community: 'medium',
  onion: 'low',
}

const TIER_COLOR = {
  academic: 'var(--ok)',
  code: 'var(--info)',
  surface: 'var(--ink-dim)',
  community: 'var(--warn)',
  onion: 'var(--bad)',
}

export default function Sources({ sources, focusSource }) {
  const [expanded, setExpanded] = useState(null)
  const [tier, setTier] = useState('all')
  const focusEvidence = useStore((s) => s.actions.focusEvidence)

  useEffect(() => {
    if (!focusSource) return
    if (tier !== 'all') {
      setTier('all')
      return
    }
    const card = document.getElementById(`source-${focusSource}`)
    if (!card) return
    const timer = window.setTimeout(() => {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 80)
    return () => window.clearTimeout(timer)
  }, [focusSource, tier])

  const tiers = ['all', ...new Set(sources.map((source) => source.tier))]
  const visible = tier === 'all' ? sources : sources.filter((source) => source.tier === tier)

  return (
    <>
      <div className="evidence-head">
        <div className="filter-row" style={{ marginBottom: 0 }}>
          {tiers.map((key) => (
            <button
              key={key}
              type="button"
              className={`chip${tier === key ? ' active' : ''}`}
              onClick={() => setTier(key)}
            >
              {key === 'all' ? `All ${sources.length}` : `${titleCase(key)} ${sources.filter((s) => s.tier === key).length}`}
            </button>
          ))}
        </div>
        <span className="chip-static" style={{ marginLeft: 'auto' }}>
          <Icon name="fingerprint" size={12} /> {sources.filter((source) => source.fetched).length} full text
        </span>
      </div>

      <div className="source-grid">
        {visible.map((source) => {
          const isOpen = expanded === source.id
          const isFocus = focusSource === source.id
          return (
            <Glass
              key={source.id}
              as="article"
              className={`source-card${isFocus ? ' focus' : ''}`}
              id={`source-${source.id}`}
              sheen
            >
              <div className="source-top">
                <span className="source-title">{source.title}</span>
                <span className="source-id">{source.id}</span>
              </div>

              <a
                className="source-domain"
                href={source.url}
                target="_blank"
                rel="noreferrer noopener"
                title={source.url}
              >
                <span className="host">{hostOf(source.url)}</span>
                <Icon name="arrow" size={11} />
              </a>

              {source.snippet && !isOpen ? <p className="source-snippet">{source.snippet}</p> : null}
              {isOpen ? (
                <p className="source-excerpt">{source.excerpt || source.snippet || 'No extracted text.'}</p>
              ) : null}

              <div className="source-meta">
                <span className="chip-static" style={{ color: TIER_COLOR[source.tier] || 'var(--ink-dim)' }}>
                  {titleCase(source.tier)}
                </span>
                <span className="chip-static">{source.engine}</span>
                <span className="chip-static">{formatNumber(source.word_count)} words</span>
                {source.published_at ? (
                  <span className="chip-static">{String(source.published_at).slice(0, 10)}</span>
                ) : null}
                {source.accessed_at ? (
                  <span className="chip-static" title="Retrieved at">retrieved {String(source.accessed_at).slice(0, 10)}</span>
                ) : null}
                {source.snapshot_url ? (
                  <a className="chip-static" href={source.snapshot_url} target="_blank" rel="noreferrer noopener" title="Wayback Machine snapshot taken at retrieval">
                    archive <Icon name="external" size={10} />
                  </a>
                ) : null}
                {source.tier === 'onion' ? <Badge tone="low" plain>Tor</Badge> : null}
                {(() => { const q = sourceQuality(source.domain); return <Badge tone={q.tone} plain>{q.label}</Badge> })()}
              </div>

              <div className="source-actions">
                <button type="button" className="btn ghost sm" onClick={() => setExpanded(isOpen ? null : source.id)}>
                  {isOpen ? 'Hide excerpt' : 'Excerpt'}
                </button>
                <button type="button" className="btn ghost sm" onClick={() => focusEvidence(source.id)}>
                  Focus evidence
                </button>
                <a className="btn ghost sm" href={source.url} target="_blank" rel="noreferrer noopener" style={{ marginLeft: 'auto' }}>
                  Open <Icon name="external" size={12} />
                </a>
              </div>
            </Glass>
          )
        })}
      </div>
    </>
  )
}
