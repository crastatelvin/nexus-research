/** Minimal rich text: paragraphs, **bold**, `code`, [S#] citations. */
import { Fragment } from 'react'
import { paragraphs } from '../lib/format.js'

const TOKEN = /(\*\*[^*]+\*\*|`[^`]+`|\[S\d{1,3}\])/g

export function Inline({ text, onCite, linkSources = true }) {
  const value = String(text ?? '')
  const parts = value.split(TOKEN)

  return parts.map((part, index) => {
    if (!part) return null
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={index} className="inline-code">
          {part.slice(1, -1)}
        </code>
      )
    }
    const cite = /^\[S(\d{1,3})\]$/.exec(part)
    if (cite) {
      const id = `S${cite[1]}`
      if (!linkSources || !onCite) return <span key={index} className="cite">{id}</span>
      return (
        <button
          key={index}
          type="button"
          className="cite"
          onClick={() => onCite(id)}
          title={`View source ${id}`}
        >
          {id}
        </button>
      )
    }
    return <Fragment key={index}>{part}</Fragment>
  })
}

export default function RichText({ text, onCite, className = '' }) {
  const blocks = paragraphs(text)
  if (!blocks.length) return null
  return (
    <div className={`rich ${className}`.trim()}>
      {blocks.map((block, index) => (
        <p key={index}>
          <Inline text={block} onCite={onCite} />
        </p>
      ))}
    </div>
  )
}
