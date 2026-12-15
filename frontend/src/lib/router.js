/** Hash router: zero dependencies, deep-linkable, works from any static host. */
import { useSyncExternalStore } from 'react'

function parse(hash) {
  const value = (hash || '').replace(/^#/, '')
  if (!value || value === '/') return { name: 'landing', path: '/' }
  const parts = value.split('/').filter(Boolean)
  if (parts[0] === 'run' && parts[1]) return { name: 'run', id: parts[1], path: value }
  if (parts[0] === 'history') return { name: 'history', path: value }
  if (parts[0] === 'settings') return { name: 'settings', path: value }
  if (parts[0] === 'access') return { name: 'access', path: value }
  if (parts[0] === 'board') return { name: 'board', path: value }
  if (parts[0] === 'login') return { name: 'login', path: value }
  if (parts[0] === 'compare' && parts[1] && parts[2]) return { name: 'compare', id: parts[1], other: parts[2], path: value }
  if (parts[0] === 'shared' && parts[1]) return { name: 'shared', id: parts[1], path: value }
  return { name: 'landing', path: '/' }
}

let current = parse(typeof window === 'undefined' ? '' : window.location.hash)
const listeners = new Set()

function emit() {
  current = parse(window.location.hash)
  for (const listener of listeners) listener()
}

if (typeof window !== 'undefined') {
  window.addEventListener('hashchange', emit)
}

function subscribe(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function snapshot() {
  return current
}

export function useRoute() {
  return useSyncExternalStore(subscribe, snapshot, snapshot)
}

export function navigate(path) {
  const target = path.startsWith('#') ? path : `#${path}`
  if (window.location.hash === target) {
    emit()
    return
  }
  window.location.hash = target
}

export function routeHref(path) {
  return `#${path}`
}
