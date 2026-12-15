import { useStore } from '../lib/store.js'
import { formatRelative } from '../lib/format.js'
import { navigate } from '../lib/router.js'
import Composer from '../components/Composer.jsx'
import { Glass, Icon } from '../components/ui.jsx'

const STAGE_CARDS = [
  {
    num: '01 · SCOUT',
    title: 'Fans out, then reads',
    body: 'Decomposes the question into orthogonal sub-questions and queries surface, academic, code, community and onion tiers in parallel. Every fetch respects robots.txt and per-host budgets.',
  },
  {
    num: '02 · ANALYST / VERIFIER',
    title: 'Extracts, then checks',
    body: 'Chunks and indexes every readable page, retrieves evidence with a hybrid lexical + semantic index, then verifies each quote character-by-character against the cited source.',
  },
  {
    num: '03 · CRITIC / SCRIBE',
    title: 'Attacks, then writes',
    body: 'An adversarial critic calibrates confidence against measured grounding, and the scribe drafts a cited brief that degrades gracefully — never silently — when evidence is thin.',
  },
]

export default function LandingPage() {
  const config = useStore((s) => s.config)
  const history = useStore((s) => s.history)
  const openRun = useStore((s) => s.actions.openRun)

  const engines = config?.engines_runtime?.length ? config.engines_runtime : config?.engines || []

  return (
    <section className="landing">
      <div className="landing-eyebrow">
        <span className="dot" />
        Five agents · verified quotes · live evidence ledger
      </div>

      <h1 className="landing-title">
        Research that shows its <em>work</em>.
      </h1>

      <p className="landing-lede">
        NEXUS runs a five-stage crew over the surface, academic, code, community and onion web.
        Every claim carries a quote, every quote is checked against its source, and everything you
        cannot verify is labelled as such.
      </p>

      <Composer />

      {engines.length ? (
        <div className="engine-strip" aria-label="Enabled engines">
          <span className="chip-static" style={{ color: 'var(--ink-faint)' }}>Engines</span>
          {engines.map((engine) => (
            <span className="chip-static" key={engine}>{engine}</span>
          ))}
          {config?.tor_configured ? <span className="chip-static" style={{ color: 'var(--ok)' }}>Tor ready</span> : null}
        </div>
      ) : null}

      <div className="landing-grid">
        {STAGE_CARDS.map((card) => (
          <Glass key={card.num} className="landing-card" sheen>
            <span className="num">{card.num}</span>
            <h3>{card.title}</h3>
            <p>{card.body}</p>
          </Glass>
        ))}
      </div>

      {history.length ? (
        <div style={{ width: 'min(1080px, 100%)', marginTop: '40px', textAlign: 'left' }}>
          <div className="panel-head">
            <span className="panel-title">Recent runs</span>
            <span className="spacer" style={{ flex: 1 }} />
            <a href="#/history" className="chip-static" style={{ height: 24 }}>
              All runs <Icon name="chevron" size={11} />
            </a>
          </div>
          <div className="source-grid">
            {history.slice(0, 3).map((item) => (
              <Glass
                key={item.run_id}
                as="button"
                type="button"
                className="source-card"
                onClick={() => {
                  navigate(`/run/${item.run_id}`)
                  openRun(item.run_id)
                }}
                style={{ textAlign: 'left' }}
              >
                <span className="history-q" style={{ WebkitLineClamp: 2 }}>{item.question}</span>
                <span className="history-meta">
                  <span className={`status-dot ${item.status}`} />
                  <span>{item.depth}</span>
                  <span>·</span>
                  <span>{formatRelative(item.created_at)}</span>
                  {item.confidence ? (
                    <span className="badge tone-muted" style={{ marginLeft: 'auto', height: 20 }}>{item.confidence}</span>
                  ) : null}
                </span>
              </Glass>
            ))}
          </div>
        </div>
      ) : null}
    </section>
  )
}
