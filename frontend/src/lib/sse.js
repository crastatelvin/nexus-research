/** Server-Sent Events over fetch, so we can send Last-Event-ID and read with a stream reader. */

import { getSessionToken } from './api.js'

const BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

export async function openEventStream(runId, { after = 0, signal, onEvent, onOpen } = {}) {
  const response = await fetch(`${BASE}/api/runs/${encodeURIComponent(runId)}/events`, {
    headers: {
      Accept: 'text/event-stream',
      ...(getSessionToken() ? { Authorization: `Bearer ${getSessionToken()}` } : {}),
      ...(after > 0 ? { 'Last-Event-ID': String(after) } : {}),
    },
    signal,
    credentials: 'include',
  })

  if (!response.ok || !response.body) {
    throw new Error(`Event stream rejected (${response.status})`)
  }

  onOpen?.()

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += value
      let boundary = buffer.indexOf('\n\n')
      while (boundary !== -1) {
        const chunk = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const event = parseChunk(chunk)
        if (event) onEvent?.(event)
        boundary = buffer.indexOf('\n\n')
      }
    }
  } finally {
    reader.releaseLock()
  }
}

function parseChunk(chunk) {
  let id = null
  const data = []
  for (const line of chunk.split('\n')) {
    if (!line || line.startsWith(':')) continue
    if (line.startsWith('id:')) id = line.slice(3).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  if (!data.length) return null
  try {
    const payload = JSON.parse(data.join('\n'))
    if (id && payload.seq == null) payload.seq = Number(id)
    return payload
  } catch {
    return null
  }
}
