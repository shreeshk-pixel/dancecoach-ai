/**
 * API client: fetch wrapper that adds the JWT (if signed in) and maps the backend error envelope to ApiError.
 * All requests go to the local backend (/api is proxied by Vite in development, by nginx in Docker).
 */
const ORIGIN = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')
const BASE = `${ORIGIN}/api/v1`

/** Prefix backend-relative URLs (videos, PDF reports) with VITE_API_BASE_URL when hosted separately. */
export const resolveApiUrl = (url) => (url && url.startsWith('/') ? `${ORIGIN}${url}` : url)
const TOKEN_KEY = 'dancecoach_token'

export class ApiError extends Error {
  /** @param {{code:string,message:string,hint?:string,status:number,details?:object}} e */
  constructor(e) {
    super(e.message)
    this.code = e.code
    this.hint = e.hint
    this.status = e.status
    this.details = e.details || {}
  }
}

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
}

function headers(extra = {}) {
  const t = tokenStore.get()
  return t ? { ...extra, Authorization: `Bearer ${t}` } : extra
}

async function handle(res) {
  if (res.status === 204) return null
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const err = new ApiError(body?.error || { code: 'INTERNAL_ERROR', message: 'Something went wrong on our side.', status: res.status })
    if (err.code === 'UNAUTHENTICATED' && tokenStore.get()) window.dispatchEvent(new Event('dancecoach:unauthenticated'))
    throw err
  }
  return body
}

const get = (p) => fetch(`${BASE}${p}`, { headers: headers() }).then(handle)
const send = (method, p, json) =>
  fetch(`${BASE}${p}`, { method, headers: headers(json ? { 'Content-Type': 'application/json' } : {}), body: json ? JSON.stringify(json) : undefined }).then(handle)

export const api = {
  meta: () => get('/meta'),
  routines: (params = {}) => get(`/routines?${new URLSearchParams({ page_size: '100', ...params })}`),
  status: (id) => get(`/analysis/${id}/status`),
  scoring: () => get('/meta/scoring'),
  results: (id) => get(`/analysis/${id}/results`),
  progress: () => get('/progress'),
  badges: () => get('/progress/badges'),
  /** @param {FormData} form */
  submit: (form) => fetch(`${BASE}/analysis`, { method: 'POST', body: form, headers: headers() }).then(handle),
  register: (body) => send('POST', '/auth/register', body),
  login: (body) => send('POST', '/auth/login', body),
  guest: () => send('POST', '/auth/guest'),
  me: () => get('/auth/me'),
  updateMe: (body) => send('PATCH', '/auth/me', body),
  /** @param {FormData} form */
  createRoutine: (form) => fetch(`${BASE}/routines`, { method: 'POST', body: form, headers: headers() }).then(handle),
  deleteRoutine: (id) => send('DELETE', `/routines/${id}`),
  /** Download the vector PDF report as a file (Authorization header or signed URL). */
  async downloadReport(url, name = 'dancecoach-report.pdf') {
    const res = await fetch(resolveApiUrl(url), { headers: headers() })
    if (!res.ok) await handle(res)
    const blob = await res.blob()
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name })
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(a.href), 2000)
  },
}

/** Poll status until done/failed. Calls onUpdate with each status payload. */
export async function pollStatus(id, onUpdate, signal) {
  for (;;) {
    if (signal?.aborted) return null
    const st = await api.status(id)
    onUpdate(st)
    if (st.status === 'done' || st.status === 'failed') return st
    await new Promise((r) => setTimeout(r, st.poll_after_ms || 1000))
  }
}
