import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import App from './App.jsx'

function json(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

beforeEach(() => {
  window.location.hash = ''
  global.fetch = vi.fn(async (input) => {
    const url = String(input)
    if (url.includes('/api/config')) {
      return json({
        app: 'NEXUS Research',
        depths: ['quick', 'standard', 'deep', 'exhaustive'],
        default_depth: 'standard',
        engines: ['duckduckgo'],
        engines_runtime: ['duckduckgo', 'wikipedia'],
        llm_available: false,
        llm_configured: false,
        tor_configured: false,
      })
    }
    if (url.includes('/api/runs')) return json([])
    return json({ detail: 'not found' }, 404)
  })
})

describe('App', () => {
  it('renders the landing composer and engine strip', async () => {
    render(<App />)
    expect(await screen.findByText(/Research that shows its/i)).toBeInTheDocument()
    expect(await screen.findByText('wikipedia')).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/What should NEXUS investigate/i)).toBeInTheDocument()
  })

  it('opens the command palette with the keyboard', async () => {
    render(<App />)
    await screen.findByText(/Research that shows its/i)
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    expect(await screen.findByRole('dialog', { name: /command palette/i })).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/Search actions/i)).toBeInTheDocument()
  })

  it('routes a run id from the hash into a loading run view', async () => {
    window.location.hash = '#/run/abc-123'
    global.fetch = vi.fn(async (input) => {
      const url = String(input)
      if (url.includes('/api/config')) {
        return json({ depths: ['quick'], engines: [], llm_available: false })
      }
      if (url.includes('/api/runs/abc-123/events')) return json([])
      if (url.includes('/api/runs/abc-123')) {
        return json({
          run_id: 'abc-123',
          question: 'What is the evidence on X?',
          status: 'running',
          mode: 'demo',
          progress: 0.1,
          options: { depth: 'quick' },
          result: null,
        })
      }
      return json([])
    })

    render(<App />)
    expect(await screen.findByText('What is the evidence on X?')).toBeInTheDocument()
    expect(screen.getAllByText(/SCOUT/i).length).toBeGreaterThan(0)
  })
})
