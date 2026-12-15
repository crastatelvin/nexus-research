import { useMemo } from 'react'
import { useStore } from '../lib/store.js'
import { hostOf, percent, sourceQuality, styleLabel } from '../lib/format.js'
import { Badge, Glass, Icon, Spinner } from './ui.jsx'
import RichText from './RichText.jsx'

const FORMATS = [
  { key: 'md', label: 'Markdown', icon: 'file' },
  { key: 'json', label: 'JSON', icon: 'copy' },
  { key: 'csv', label: 'CSV', icon: 'layers2' },
  { key: 'bibtex', label: 'BibTeX', icon: 'book' },
  { key: 'html', label: 'HTML', icon: 'file' },
  { key: 'txt', label: 'Text', icon: 'file' },
  { key: 'zip', label: 'ZIP · all', icon: 'download' },
  { key: 'bundle', label: 'Bundle', icon: 'layers' },
  { key: 'print', label: 'PDF', icon: 'download' },
]

export default function ReportView({ result }) {
  const exportRun = useStore((s) => s.actions.exportRun)
  const exporting = useStore((s) => s.exporting)
  const focusSource = useStore((s) => s.actions.focusSource)
  const report = result.report || {}
  const citations = report.citations?.length
    ? report.citations
    : (result.sources || []).map((source) => ({
        id: source.id,
        title: source.title,
        url: source.url,
        domain: source.domain,
      }))

  const date = useMemo(
    () => new Date().toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' }),
    [],
  )

  return (
    <div className="report-layout">
      <div className="run-actions no-print">
        {FORMATS.map((format) => (
          <button
            key={format.key}
            type="button"
            className="btn sm"
            onClick={() => exportRun(format.key)}
            disabled={exporting}
            title={format.key === 'print' ? 'Print or save as PDF' : `Download ${format.label}`}
          >
            {exporting ? <Spinner size={13} /> : <Icon name={format.icon} size={13} />}
            {format.label}
          </button>
        ))}
      </div>

      <Glass as="article" className="report-paper">
        <h1 className="doc-title">{report.title || `Research Brief: ${result.question}`}</h1>

        <div className="doc-meta">
          <span>{date}</span>
          <span>{result.mode === 'demo' ? 'Demo evidence' : 'Live evidence'}</span>
          <span>{result.options?.depth} depth</span>
          <span>{result.sources?.length || 0} sources</span>
          <span>{result.critique?.confidence || '—'} confidence</span>
          <span>{styleLabel(report.style || result.options?.report_style)}</span>
        </div>

        <div className="doc-ribbon">
          <Badge tone={result.critique?.confidence === 'HIGH' ? 'ok' : result.critique?.confidence === 'LOW' ? 'bad' : 'medium'}>
            {result.critique?.confidence || '—'} confidence
          </Badge>
          <Badge tone="info" plain>
            {percent(result.verification?.coverage || 0)} of quotes verbatim-verified
          </Badge>
          <Badge tone="muted" plain>
            {result.verification?.distinct_domains || 0} distinct domains
          </Badge>
        </div>

        {report.executive_summary ? (
          <section className="doc-section">
            <h2>Executive summary</h2>
            <RichText text={report.executive_summary} onCite={focusSource} />
          </section>
        ) : null}

        {report.background ? (
          <section className="doc-section">
            <h2>Background</h2>
            <RichText text={report.background} onCite={focusSource} />
          </section>
        ) : null}

        {report.analysis ? (
          <section className="doc-section">
            <h2>Analysis</h2>
            <RichText text={report.analysis} onCite={focusSource} />
          </section>
        ) : null}

        {report.key_findings?.length ? (
          <section className="doc-section">
            <h2>Key findings</h2>
            <ol>
              {report.key_findings.map((finding) => (
                <li key={finding}>
                  <RichText text={finding} onCite={focusSource} />
                </li>
              ))}
            </ol>
          </section>
        ) : null}

        {report.critical_perspectives ? (
          <section className="doc-section">
            <h2>Critical perspectives</h2>
            <RichText text={report.critical_perspectives} onCite={focusSource} />
          </section>
        ) : null}

        {report.recommendations?.length ? (
          <section className="doc-section">
            <h2>Recommendations</h2>
            <ul>
              {report.recommendations.map((item) => (
                <li key={item}>
                  <RichText text={item} onCite={focusSource} />
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {report.limitations?.length ? (
          <section className="doc-section callout-warn">
            <h2>Limitations</h2>
            <ul>
              {report.limitations.map((item) => (
                <li key={item}>
                  <RichText text={item} onCite={focusSource} />
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {report.conclusion ? (
          <section className="doc-section">
            <h2>Conclusion</h2>
            <RichText text={report.conclusion} onCite={focusSource} />
          </section>
        ) : null}

        <section className="doc-section">
          <h2>Sources</h2>
          <ul>
            {citations.map((citation) => (
              <li key={citation.id}>
                <span>
                  <button type="button" className="cite" onClick={() => focusSource(citation.id)}>
                    {citation.id}
                  </button>{' '}
                  {citation.title} —{' '}
                  <a className="link" href={citation.url} target="_blank" rel="noreferrer noopener">
                    {hostOf(citation.url)}
                  </a>{' '}
                  {(() => { const q = sourceQuality(citation.domain || hostOf(citation.url)); return <Badge tone={q.tone} plain>{q.label}</Badge> })()}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </Glass>
    </div>
  )
}
