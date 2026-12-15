import { describe, expect, it } from 'vitest'
import {
  confidenceTone,
  formatCompact,
  formatDuration,
  hostOf,
  paragraphs,
  percent,
  truncate,
  verdictTone,
} from './format.js'

describe('format helpers', () => {
  it('formats durations across scales', () => {
    expect(formatDuration(420)).toBe('420ms')
    expect(formatDuration(3_400)).toBe('3.4s')
    expect(formatDuration(64_000)).toBe('1m 4s')
    expect(formatDuration(null)).toBe('—')
  })

  it('percent rounds to whole numbers', () => {
    expect(percent(0.876)).toBe('88%')
    expect(percent(undefined)).toBe('0%')
  })

  it('extracts hosts without www', () => {
    expect(hostOf('https://www.example.com/a/b')).toBe('example.com')
    expect(hostOf('not a url')).toBe('not a url')
  })

  it('compacts large numbers', () => {
    expect(formatCompact(999)).toBe('999')
    expect(formatCompact(1200)).toBe('1.2K')
  })

  it('splits paragraphs on blank lines only', () => {
    expect(paragraphs('one\nstill one\n\ntwo')).toEqual(['one\nstill one', 'two'])
    expect(paragraphs('')).toEqual([])
  })

  it('truncates with an ellipsis', () => {
    expect(truncate('abcdefghij', 6)).toBe('abcde…')
    expect(truncate('short', 10)).toBe('short')
  })

  it('maps tone names', () => {
    expect(confidenceTone('HIGH')).toBe('high')
    expect(confidenceTone('LOW')).toBe('low')
    expect(confidenceTone('MEDIUM')).toBe('medium')
    expect(verdictTone('supported')).toBe('ok')
    expect(verdictTone('partial')).toBe('medium')
    expect(verdictTone('unsupported')).toBe('bad')
    expect(verdictTone('???')).toBe('muted')
  })
})

describe('source quality + style labels', () => {
  it('grades provenance by domain', async () => {
    const { sourceQuality, styleLabel } = await import('./format.js')
    expect(sourceQuality('arxiv.org').tone).toBe('ok')
    expect(sourceQuality('cs.stanford.edu').tone).toBe('ok')
    expect(sourceQuality('www.gov.uk').tone).toBe('info')
    expect(sourceQuality('reuters.com').tone).toBe('medium')
    expect(sourceQuality('dark.example.onion').tone).toBe('bad')
    expect(sourceQuality('random-blog.example').label).toBe('Open web')
    expect(styleLabel('rti')).toBe('RTI-ready brief')
    expect(styleLabel('nope')).toBe('Analytical brief')
  })
})
