import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client.js'
import ErrorBanner from '../components/ErrorBanner.jsx'
import { useAuth } from '../auth/AuthContext.jsx'

const input = 'w-full mt-1 px-3 py-2 rounded-[14px] bg-base border border-border-control'

function Profile() {
  const { user, logout, setUser } = useAuth()
  const [msg, setMsg] = useState(null)
  const [error, setError] = useState(null)
  async function save(patch) {
    try { setUser((await api.updateMe(patch)).user); setMsg('Saved.') } catch (e) { setError(e) }
  }
  return (
    <div className="max-w-xl space-y-4 rise">
      <h1 className="text-3xl font-bold">Profile</h1>
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      <div className="card p-6 space-y-3">
        <p className="text-xl font-semibold">{user.display_name}</p>
        <p className="text-muted text-sm">{user.email || 'Guest account (no email)'}</p>
        <p className="text-sm">Role: <span className={user.role === 'admin' ? 'text-pink-400 font-semibold' : 'text-teal-400'}>{user.role}</span>
          {user.is_guest && <span className="ml-2 text-warn">· guest</span>}</p>
        <label className="block text-sm">Default difficulty
          <select className={input} value={user.preferred_difficulty} onChange={(e) => save({ preferred_difficulty: e.target.value })}>
            {['beginner', 'intermediate', 'pro'].map((d) => <option key={d}>{d}</option>)}</select></label>
        <label className="flex gap-3 items-center text-sm"><input type="checkbox" checked={user.default_retain_video} className="accent-pink-400"
          onChange={(e) => save({ default_retain_video: e.target.checked })} /> Keep my videos by default (off = delete after analysis)</label>
        {msg && <p className="text-ok text-sm" role="status">{msg}</p>}
        <button onClick={logout} className="px-4 py-2 rounded-[14px] border border-border-control hover:bg-raised">Sign out</button>
      </div>
    </div>
  )
}

export default function Auth() {
  const { user, login, register, guest, meta, ready } = useAuth()
  const nav = useNavigate()
  const [tab, setTab] = useState('login')
  const [f, setF] = useState({ email: '', password: '', display_name: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  if (!ready) return <p className="text-muted animate-pulse">Loading…</p>
  if (user) return <Profile />
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError(null)
    try {
      if (tab === 'login') await login(f.email, f.password)
      else await register({ ...f, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC' })
      nav('/progress')
    } catch (err) {
      setError(err instanceof ApiError ? err : { code: 'INTERNAL_ERROR', message: 'Cannot reach the backend.' })
    } finally { setBusy(false) }
  }
  return (
    <div className="max-w-md mx-auto space-y-4 rise">
      <div className="rounded-[14px] border border-warn/60 bg-warn/10 p-3 text-sm" role="status">
        You are in <b>guest mode</b>{meta?.auth_mode === 'off' ? ' (sign-in is turned off on this server)' : ''}. Sign in for a personal history and streaks.
      </div>
      <div className="card p-6 space-y-4">
        <div role="tablist" className="flex gap-2">
          {[['login', 'Sign in'], ['register', 'Create account']].map(([k, l]) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
              className={`flex-1 py-2 rounded-[14px] text-sm font-semibold ${tab === k ? 'bg-raised' : 'text-muted'}`}>{l}</button>
          ))}
        </div>
        <ErrorBanner error={error} onDismiss={() => setError(null)} />
        <form onSubmit={submit} className="space-y-3">
          {tab === 'register' && <label className="block text-sm">Display name<input required maxLength={60} value={f.display_name} onChange={set('display_name')} className={input} /></label>}
          <label className="block text-sm">Email<input required type="email" autoComplete="email" value={f.email} onChange={set('email')} className={input} /></label>
          <label className="block text-sm">Password<input required type="password" minLength={tab === 'register' ? 10 : undefined}
            autoComplete={tab === 'login' ? 'current-password' : 'new-password'} value={f.password} onChange={set('password')} className={input} />
            {tab === 'register' && <span className="text-xs text-muted">At least 10 characters. Stored as an Argon2id hash.</span>}</label>
          <button disabled={busy} className="w-full py-3 rounded-[14px] bg-purple-600 text-white font-semibold disabled:opacity-40">
            {busy ? 'Please wait…' : tab === 'login' ? 'Sign in' : 'Create account'}</button>
        </form>
        {meta?.guest_mode !== false && meta?.auth_mode !== 'off' && (
          <button onClick={() => guest().then(() => nav('/analyse')).catch(setError)} className="w-full text-sm text-muted underline">
            Continue as a private guest (own history, no email)</button>
        )}
      </div>
    </div>
  )
}
