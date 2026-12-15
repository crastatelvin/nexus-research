import { useMemo, useState } from 'react'
import { useStore } from '../lib/store.js'
import { verdictTone } from '../lib/format.js'
import { Badge, Glass, Icon } from './ui.jsx'

const FILTERS = ['all', 'supported', 'partial', 'unsupported']

export default function Evidence({ findings, sources }) {
  const [filter, setFilter] = useState('all')
  const filterBySource = useStore((s) => s.actions.filterSource)
  const sourceFilter = useStore((s) => s.focusSource)

  const sourceMap = useMemo(() => Object.fromEntries(sources.map((s) => [s.id, s])), [sources])

  const visible = useMemo(() => {
    return findings.filter((finding) => {
      const claim = finding.claims?.[0]
      if (sourceFilter && !finding.source_ids.includes(sourceFilter)) return false
      if (filter === 'all') return true
      return claim?.verdict === filter
    })
  }, [findings, filter, sourceFilter])

  const counts = useMemo(() => {
    const tally = { supported: 0, partial: 0, unsupported: 0 }
    for (const finding of findings) {
      const verdict = finding.claims?.[0]?.verdict
      if (verdict in tally) tally[verdict] += 1
    }
    return tally
  }, [findings])

  return (
    <>
      <div className="evidence-head">
        <span className="panel-title">Findings</span>
        <span className="chip-static">{findings.length}</span>
        <span className="spacer" style={{ flex: 1 }} />
        <div className="filter-row" style={{ marginBottom: 0 }}>
          {FILTERS.map((key) => (
            <button
              key={key}
              type="button"
              className={`chip${filter === key ? ' active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {key === 'all' ? 'All' : key[0].toUpperCase() + key.slice(1)}
              {key !== 'all' ? <span style={{ opacity: 0.6 }}>{counts[key]}</span> : null}
            </button>
          ))}
        </div>
      </div>

      {sourceFilter ? (
        <div className="evidence-head">
          <Badge tone="info" plain>
            Filtered to {sourceFilter} · {sourceMap[sourceFilter]?.domain}
          </Badge>
          <button type="button" className="btn ghost sm" onClick={() => filterBySource(null)}>
            Clear
          </button>
        </div>
      ) : null}

      {visible.length === 0 ? (
        <Glass className="empty">
          <span className="glyph"><Icon name="search" size={26} /></span>
          <span>No findings match this filter.</span>
        </Glass>
      ) : (
        <div className="evidence-list">
          {visible.map((finding) => {
            const claim = finding.claims?.[0]
            const verdict = claim?.verdict || 'unverified'
            return (
              <Glass key={finding.id} as="article" className="finding" sheen>
                <div className="finding-head">
                  <span className="source-id">{finding.id}</span>
                  <span className="finding-statement">{finding.statement}</span>
                  <Badge tone={verdictTone(verdict)}>{verdict}</Badge>
                </div>

                {claim?.quote || finding.quote ? (
                  <blockquote className="quote">{claim?.quote || finding.quote}</blockquote>
                ) : null}

                <div className="finding-foot">
                  <span className={`badge tone-${verdictTone(verdict)}`} style={{ height: 22 }}>
                    {finding.confidence} confidence
                  </span>

                  {finding.source_ids.map((id) => (
                    <button
                      key={id}
                      type="button"
                      className="cite"
                      title={sourceMap[id]?.title || id}
                      onClick={() => filterBySource(id)}
                    >
                      {id}
                    </button>
                  ))}

                  {claim?.support != null ? (
                    <>
                      <span className="support-bar" style={{ '--v': `${Math.round(claim.support * 100)}%`, '--tone': `var(--${verdictTone(verdict) === 'ok' ? 'ok' : verdictTone(verdict) === 'bad' ? 'bad' : 'warn'})` }}>
                        <span />
                      </span>
                      <span>{Math.round(claim.support * 100)}% match</span>
                    </>
                  ) : null}

                  {claim?.note ? <span style={{ marginLeft: 'auto' }}>{claim.note}</span> : null}
                </div>
              </Glass>
            )
          })}
        </div>
      )}
    </>
  )
}
