import { useEffect, useState } from 'react'
import { useStore } from '../lib/store.js'
import { Glass, Icon } from '../components/ui.jsx'

function CopyBlock({ title, code, notify }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(code)
      notify(`${title} copied`)
    } catch {
      notify('Copy failed — select the text manually')
    }
  }
  return (
    <div className="copy-block">
      <div className="copy-block-head">
        <span>{title}</span>
        <button type="button" className="btn ghost sm" onClick={copy}>
          <Icon name="copy" size={12} /> Copy
        </button>
      </div>
      <pre>{code}</pre>
    </div>
  )
}

export default function AccessPage() {
  const notify = useStore((s) => s.actions.notify)
  const config = useStore((s) => s.config)
  const [routeCount, setRouteCount] = useState(null)
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://127.0.0.1:8000'
  const authMode = config?.auth_mode || 'off'

  useEffect(() => {
    let alive = true
    fetch('/openapi.json', { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then((spec) => { if (alive && spec?.paths) setRouteCount(Object.keys(spec.paths).length) })
      .catch(() => {})
    return () => { alive = false }
  }, [])

  const mcpConfig = JSON.stringify({
    mcpServers: {
      nexus: {
        command: 'python',
        args: ['-m', 'nexus.mcp_server'],
        cwd: '/absolute/path/to/nexus-research/backend',
        env: {
          NEXUS_API_BASE: origin,
          NEXUS_API_KEY: '',
        },
      },
    },
  }, null, 2)

  const cliExamples = [
    'python -m nexus.cli health',
    'python -m nexus.cli providers --test all',
    'python -m nexus.cli run "Does X cause Y?" --depth deep --wait',
    'python -m nexus.cli run "Q?" --tiers academic,code --report-style investigative',
    'python -m nexus.cli list --status running',
    'python -m nexus.cli export <run_id> --format html --out brief.html',
  ].join('\n')

  return (
    <section className="settings-wrap">
      <div className="settings-head">
        <div>
          <div className="kicker">Access</div>
          <h1 className="settings-title">MCP, CLI &amp; API</h1>
          <p className="settings-sub">
            Drive NEXUS from other agents and scripts. The MCP server exposes the same
            verified-research pipeline as tools; the CLI covers the terminal;
            the REST API underneath both{routeCount ? ` serves ${routeCount} route groups` : ''}.
          </p>
        </div>
      </div>

      <div className="access-grid">
        <Glass className="access-card" sheen>
          <h2><Icon name="terminal" size={16} /> MCP server (for other agents)</h2>
          <p>
            Tools: <code className="inline-code">nexus_research</code> (start + wait, returns a
            cited summary), <code className="inline-code">nexus_run_status</code>,{' '}
            <code className="inline-code">nexus_run_result</code>,{' '}
            <code className="inline-code">nexus_list_runs</code>,{' '}
            <code className="inline-code">nexus_export</code>,{' '}
            <code className="inline-code">nexus_providers</code>,{' '}
            <code className="inline-code">nexus_health</code>. Paste into Claude Code, Cursor or
            any MCP client — set <code className="inline-code">cwd</code> to this repo’s{' '}
            <code className="inline-code">backend/</code> folder and point{' '}
            <code className="inline-code">NEXUS_API_BASE</code> at a running server.
          </p>
          <CopyBlock title="mcpServers config" code={mcpConfig} notify={notify} />
        </Glass>

        <Glass className="access-card" sheen>
          <h2><Icon name="zap" size={16} /> CLI</h2>
          <p>
            From <code className="inline-code">backend/</code> with the venv active. Auth key via{' '}
            <code className="inline-code">NEXUS_API_KEY</code> or{' '}
            <code className="inline-code">--key</code>; server via{' '}
            <code className="inline-code">--base</code> /{' '}
            <code className="inline-code">NEXUS_API_BASE</code>.
          </p>
          <CopyBlock title="Examples" code={cliExamples} notify={notify} />
        </Glass>

        <Glass className="access-card" sheen>
          <h2><Icon name="layers" size={16} /> REST API</h2>
          <p>
            Base <code className="inline-code">{origin}/api</code> · auth mode:{' '}
            <strong>{authMode}</strong>
            {authMode === 'shared' ? ' — send Authorization: Bearer <key> (or ?api_key= for downloads)' : ''}
            {authMode === 'users' ? ' — session cookie, Bearer session token, or the admin API key' : ''}
            {authMode === 'off' ? ' — open (local dev)' : ''}. Live runs stream over SSE at{' '}
            <code className="inline-code">/api/runs/&#123;id&#125;/events</code> with{' '}
            <code className="inline-code">Last-Event-ID</code> resume.
          </p>
          <CopyBlock
            title="curl smoke test"
            code={`curl ${origin}/api/health\ncurl -X POST ${origin}/api/runs \\\n  -H 'content-type: application/json' \\\n  -d '{"question":"Does X cause Y?","depth":"quick","mode":"demo"}'`}
            notify={notify}
          />
        </Glass>

        <Glass className="access-card" sheen>
          <h2><Icon name="eyeoff" size={16} /> Privacy posture</h2>
          <ul className="bullet-list">
            <li><span><strong>Incognito runs</strong> never appear in history/board, bypass the search cache, and are purged 15 minutes after completion (and on boot/shutdown).</span></li>
            <li><span>Runs, events and public-page caches persist in one local SQLite file (<code className="inline-code">backend/.nexus/</code>) — delete it to wipe everything.</span></li>
            <li><span>Provider keys live only in server env vars; the API never returns them.</span></li>
            <li><span>Onion fetching requires your own Tor proxy (<code className="inline-code">NEXUS_TOR_PROXY</code>); nothing leaves the machine except the sources you query.</span></li>
            <li><span>Share links are public to anyone with the link for 7 days — treat them like publishing.</span></li>
          </ul>
        </Glass>
      </div>
    </section>
  )
}
