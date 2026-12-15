/** Formatting helpers — no dependencies, locale-stable output. */

const DAY = 86_400_000

export function parseDate(value) {
  if (!value) return null
  const date = value instanceof Date ? value : new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatRelative(value) {
  const date = parseDate(value)
  if (!date) return '—'
  const diff = Date.now() - date.getTime()
  if (diff < 45_000) return 'just now'
  if (diff < 3_600_000) return `${Math.round(diff / 60_000)}m ago`
  if (diff < DAY) return `${Math.round(diff / 3_600_000)}h ago`
  if (diff < 7 * DAY) return `${Math.round(diff / DAY)}d ago`
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

export function formatClock(value) {
  const date = parseDate(value)
  if (!date) return ''
  return date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function formatNumber(value) {
  if (value == null) return '0'
  return Number(value).toLocaleString()
}

export function formatCompact(value) {
  const number = Number(value || 0)
  if (number < 1000) return String(number)
  return new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(number)
}

export function formatDuration(ms) {
  if (ms == null) return '—'
  if (ms < 1000) return `${Math.round(ms)}ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)}s`
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`
}

export function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url || ''
  }
}

export function percent(value) {
  return `${Math.round((Number(value) || 0) * 100)}%`
}

export function confidenceTone(confidence) {
  const value = String(confidence || '').toUpperCase()
  if (value === 'HIGH') return 'high'
  if (value === 'LOW') return 'low'
  return 'medium'
}

export function verdictTone(verdict) {
  return { supported: 'ok', partial: 'medium', unsupported: 'bad' }[verdict] || 'muted'
}

export function statusTone(status) {
  return {
    complete: 'ok',
    running: 'info',
    queued: 'info',
    error: 'bad',
    cancelled: 'medium',
  }[status] || 'muted'
}

export function titleCase(value) {
  return String(value || '')
    .replace(/[-_]/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

/** Split text into paragraphs on blank lines, defensively. */
export function paragraphs(text) {
  if (!text) return []
  return String(text)
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean)
}

export function truncate(text, max = 160) {
  const value = String(text || '')
  return value.length > max ? `${value.slice(0, max - 1).trimEnd()}…` : value
}


const PEER_DOMAINS = [
  'arxiv.org', 'pubmed.ncbi.nlm.nih.gov', 'nature.com', 'science.org', 'sciencedirect.com',
  'springer.com', 'wiley.com', 'ieee.org', 'acm.org', 'dl.acm.org', 'thelancet.com',
  'nejm.org', 'plos.org', 'openalex.org', 'semanticscholar.org', 'europepmc.org',
]

/** Reader-facing provenance grade for a source domain (heuristic, transparent). */
export function sourceQuality(domain) {
  const d = (domain || '').toLowerCase()
  if (!d) return { label: 'Open web', tone: 'muted' }
  if (PEER_DOMAINS.some((known) => d === known || d.endsWith(`.${known}`)) || d.endsWith('.edu')) {
    return { label: 'Peer-reviewed likely', tone: 'ok' }
  }
  if (d.endsWith('.gov') || d.endsWith('.gov.uk') || d.includes('europa.eu') || d === 'who.int') {
    return { label: 'Official source', tone: 'info' }
  }
  if (/\b(reuters\.com|apnews\.com|bbc\.(com|co\.uk)|theguardian\.com|nytimes\.com|ft\.com|economist\.com)\b/.test(d)) {
    return { label: 'Newsroom', tone: 'medium' }
  }
  if (d.endsWith('.onion')) return { label: 'Onion service', tone: 'bad' }
  return { label: 'Open web', tone: 'muted' }
}

export function styleLabel(style) {
  return {
    analytical: 'Analytical brief',
    investigative: 'Investigative report',
    rti: 'RTI-ready brief',
    briefing: 'Public-interest briefing',
  }[style] || 'Analytical brief'
}
