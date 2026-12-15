/** Shared primitives: glass surface with specular sheen, icons, badges, meters. */
import { useCallback, useRef } from 'react'

export function Glass({ as: Tag = 'div', className = '', sheen = false, children, ...rest }) {
  const ref = useRef(null)

  const onPointerMove = useCallback(
    (event) => {
      if (!sheen || !ref.current) return
      const rect = ref.current.getBoundingClientRect()
      ref.current.style.setProperty('--mx', `${event.clientX - rect.left}px`)
      ref.current.style.setProperty('--my', `${event.clientY - rect.top}px`)
    },
    [sheen],
  )

  return (
    <Tag
      ref={ref}
      className={`glass${sheen ? ' sheen' : ''} ${className}`.trim()}
      onPointerMove={sheen ? onPointerMove : undefined}
      {...rest}
    >
      {children}
    </Tag>
  )
}

export function Meter({ value = 0, shimmer = false, label }) {
  const pct = Math.max(0, Math.min(100, Math.round((value || 0) * 100)))
  return (
    <div
      className={`meter${shimmer ? ' shimmer' : ''}`}
      style={{ '--value': `${pct}%` }}
      role="progressbar"
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label || 'Progress'}
    />
  )
}

export function Ring({ value = 0, label, size = 'md', tone }) {
  const pct = Math.round((value || 0) * 100)
  return (
    <div
      className={`ring${size === 'sm' ? ' sm' : ''}`}
      style={{ '--p': pct, ...(tone ? { '--accent': `var(--${tone})` } : {}) }}
      data-label={label ?? `${pct}%`}
      title={label ? `${label} — ${pct}%` : `${pct}%`}
    />
  )
}

export function Badge({ tone = 'muted', plain = false, children, className = '' }) {
  return <span className={`badge tone-${tone}${plain ? ' plain' : ''} ${className}`.trim()}>{children}</span>
}

const PATHS = {
  search: 'M11 11l7 7M4.5 10.5a6 6 0 1 1 12 0 6 6 0 0 1-12 0Z',
  arrow: 'M7 17 17 7M9 7h8v8',
  command: 'M9 3a3 3 0 0 1 3 3v3H9a3 3 0 1 1 0-6ZM15 3a3 3 0 0 0-3 3v3h3a3 3 0 1 0 0-6ZM9 21a3 3 0 0 0 3-3v-3H9a3 3 0 1 0 0 6ZM15 21a3 3 0 0 1-3-3v-3h3a3 3 0 1 1 0 6Z',
  play: 'M8 5.5v13l11-6.5-11-6.5Z',
  stop: 'M7 7h10v10H7z',
  download: 'M12 3v12m0 0 4.5-4.5M12 15l-4.5-4.5M4 19h16',
  moon: 'M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z',
  sun: 'M12 4.2V2m0 20v-2.2M4.2 12H2m20 0h-2.2M5.6 5.6 4 4m16 16-1.6-1.6M5.6 18.4 4 20M18.4 5.6 20 4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  history: 'M3 12a9 9 0 1 0 3-6.7M3 4v5h5M12 8v4.5l3 1.8',
  spark: 'M12 3v4m0 10v4M3 12h4m10 0h4M6.3 6.3l2.8 2.8m5.8 5.8 2.8 2.8m0-11.4-2.8 2.8m-5.8 5.8-2.8 2.8',
  check: 'm5 12.5 4.5 4.5L19 7',
  alert: 'M12 8v5m0 3.5v.1M10.3 3.6 2.6 17a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 3.6a2 2 0 0 0-3.4 0Z',
  chevron: 'm9 5 7 7-7 7',
  file: 'M6 2.5h7l5 5V21.5H6V2.5ZM13 2.5v5h5',
  book: 'M4 4.5A2.5 2.5 0 0 1 6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15ZM20 17H6.5A2.5 2.5 0 0 0 4 19.5',
  layers: 'm12 3 9 5-9 5-9-5 9-5Zm9 9-9 5-9-5m18 4-9 5-9-5',
  x: 'M6 6l12 12M18 6 6 18',
  copy: 'M9 9h11v11H9V9ZM5 15H4V4h11v1',
  external: 'M14 4h6v6M20 4l-8 8M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5',
  fingerprint: 'M12 2a8 8 0 0 0-8 8v3m16 0v-3a8 8 0 0 0-8-8Zm-4 20c0-3 0-5 1-7m-5 6c0-4 0-7 3-9m6 10c0-3 0-6-2-8',
  layers2: 'M4 7h16M4 12h16M4 17h10',
  gear: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm7.4-1.7.6 2.2-2.1 1.2-1.7-1.5a8.5 8.5 0 0 1-1.9 1.1L13.9 18H10l-.4-2.7a8.5 8.5 0 0 1-1.9-1.1L6 15.7 3.9 14.5l.6-2.2a8.4 8.4 0 0 1 0-2.6L3.9 7.5 6 6.3l1.7 1.5a8.5 8.5 0 0 1 1.9-1.1L10 4h3.9l.4 2.7a8.5 8.5 0 0 1 1.9 1.1L18 6.3l2.1 1.2-.7 2.2a8.4 8.4 0 0 1 0 2.6Z',
  zap: 'M13 2 4.5 13.5H11L9.5 22 19 10h-6.5L13 2Z',
  logout: 'M9 21H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3M16 17l5-5-5-5M21 12H9',
  user: 'M19 21v-1a7 7 0 0 0-14 0v1M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  share: 'M12 15V3m0 0L8 7m4-4 4 4M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7',
  menu: 'M4 7h16M4 12h16M4 17h16',
  terminal: 'm5 8 4 4-4 4M12 19h7',
  eyeoff: 'M3 3l18 18M10.6 5.2A9.8 9.8 0 0 1 12 5c5 0 8.5 4.5 10 7a13.6 13.6 0 0 1-2.3 2.9M6.6 6.9A13.4 13.4 0 0 0 2 12c1.5 2.5 5 7 10 7 1.5 0 2.9-.4 4.1-1M9.9 9.9a3 3 0 0 0 4.2 4.2',
  bot: 'M12 8V4H8M4 8h16v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V8ZM2 14h2M20 14h2M9 13.5v1.5M15 13.5v1.5',
  shield: 'M12 3l7 2.8V11c0 5-3.4 8.1-7 10-3.6-1.9-7-5-7-10V5.8L12 3Z',
  key: 'M17.9 8.1a5.5 5.5 0 1 0-7.8 7.8L3 23v-4l-1-1 7.1-7.1a5.5 5.5 0 0 1 6.9-6.9l3-3 3 3-2.6 2.6a5.5 5.5 0 0 1-1.5 1.5Z',
  globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3.6 9h16.8M3.6 15h16.8M12 3a14.5 14.5 0 0 1 0 18M12 3a14.5 14.5 0 0 0 0 18',
  list: 'M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01',
  eye: 'M2.5 12S6 5 12 5s9.5 7 9.5 7-3.5 7-9.5 7-9.5-7-9.5-7ZM12 12a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
}

export function Icon({ name, size = 16, className = '' }) {
  const path = PATHS[name]
  if (!path) return null
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d={path} />
    </svg>
  )
}

export function IconText({ name, children, ...rest }) {
  return (
    <span {...rest}>
      <Icon name={name} size={14} /> {children}
    </span>
  )
}

export function Spinner({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true" className="spin">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.2" strokeWidth="2.5" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
        <animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="0.9s" repeatCount="indefinite" />
      </path>
    </svg>
  )
}
