/** Tiny API client. Same-origin by default; VITE_API_BASE overrides for remote use. */

const BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

const KEY_STORAGE = 'nexus.apiKey'

export function getApiKey() {
  try {
    return localStorage.getItem(KEY_STORAGE) || import.meta.env.VITE_API_KEY || ''
  } catch {
    return ''
  }
}

const SESSION_STORAGE = 'nexus.sessionToken'

export function getSessionToken() {
  try { return localStorage.getItem(SESSION_STORAGE) || '' } catch { return '' }
}

export function setSessionToken(value) {
  try {
    if (value) localStorage.setItem(SESSION_STORAGE, value)
    else localStorage.removeItem(SESSION_STORAGE)
  } catch { /* storage unavailable */ }
}

export function setApiKey(value) {
  try {
    if (value) localStorage.setItem(KEY_STORAGE, value)
    else localStorage.removeItem(KEY_STORAGE)
  } catch {
    /* storage unavailable — ignore */
  }
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function csrfToken() {
  try {
    const match = /(?:^|; )nexus_csrf=([^;]+)/.exec(document.cookie)
    return match ? decodeURIComponent(match[1]) : ''
  } catch {
    return ''
  }
}

async function request(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const sessionToken = getSessionToken()
  const key = getApiKey()
  if (sessionToken) headers.Authorization = `Bearer ${sessionToken}`
  else if (key) headers.Authorization = `Bearer ${key}`
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) {
    const csrf = csrfToken()
    if (csrf) headers['X-CSRF-Token'] = csrf
  }

  const response = await fetch(`${BASE}${path}`, {
    method,
    headers,
    credentials: 'include',
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })

  if (!response.ok) {
    let detail = response.statusText
    try {
      const payload = await response.json()
      detail = typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail ?? payload)
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail || `Request failed (${response.status})`, response.status)
  }

  if (response.status === 204) return null
  const type = response.headers.get('content-type') || ''
  return type.includes('application/json') ? response.json() : response.text()
}

export const api = {
  config: () => request('/api/config'),
  health: () => request('/api/health'),
  providers: () => request('/api/providers'),
  testProvider: (name) => request(`/api/providers/${encodeURIComponent(name)}/test`, { method: 'POST' }),
  torStatus: () => request('/api/network/tor-status'),
  userProviders: () => request('/api/user-providers'),
  createUserProvider: (payload) => request('/api/user-providers', { method: 'POST', body: payload }),
  deleteUserProvider: (id) => request(`/api/user-providers/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  testUserProvider: (id) => request(`/api/user-providers/${encodeURIComponent(id)}/test`, { method: 'POST' }),
  createRun: (payload) => request('/api/runs', { method: 'POST', body: payload }),
  getRun: (id) => request(`/api/runs/${encodeURIComponent(id)}`),
  listRuns: (limit = 24, project = null) =>
    request(`/api/runs?limit=${limit}${project ? `&project=${encodeURIComponent(project)}` : ''}`),
  createBatch: (payload) => request('/api/runs/batch', { method: 'POST', body: payload }),
  followup: (id, question) => request(`/api/runs/${encodeURIComponent(id)}/followup`, { method: 'POST', body: { question } }),
  projects: () => request('/api/projects'),
  setProject: (id, project) =>
    request(`/api/runs/${encodeURIComponent(id)}/project`, { method: 'POST', body: { project } }),
  importBundle: (bundle) => request('/api/runs/import', { method: 'POST', body: { bundle } }),
  createShare: (id) => request(`/api/runs/${encodeURIComponent(id)}/share`, { method: 'POST' }),
  sharedRun: (token) => request(`/api/shared/${encodeURIComponent(token)}`),
  cancelRun: (id) => request(`/api/runs/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  deleteRun: (id) => request(`/api/runs/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  events: (id, after = 0) =>
    request(`/api/runs/${encodeURIComponent(id)}/events.json?after=${after}`),
  me: () => request('/api/auth/me'),
  login: (email, password) => request('/api/auth/login', { method: 'POST', body: { email, password } }),
  register: (email, password, displayName = '') =>
    request('/api/auth/register', { method: 'POST', body: { email, password, display_name: displayName } }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  changePassword: (currentPassword, newPassword) =>
    request('/api/auth/change-password', { method: 'POST', body: { current_password: currentPassword, new_password: newPassword } }),
}

export function exportUrl(id, format) {
  const key = getApiKey()
  const suffix = key ? `&api_key=${encodeURIComponent(key)}` : ''
  return `${BASE}/api/runs/${encodeURIComponent(id)}/export?format=${format}${suffix}`
}

export async function downloadExport(id, format) {
  const response = await fetch(exportUrl(id, format))
  if (!response.ok) throw new ApiError(`Export failed (${response.status})`, response.status)
  const blob = await response.blob()
  const disposition = response.headers.get('content-disposition') || ''
  const match = /filename="?([^"]+)"?/.exec(disposition)
  const name = match ? match[1] : `nexus-${id.slice(0, 8)}.${format}`
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = name
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return name
}

export { BASE as API_BASE }
